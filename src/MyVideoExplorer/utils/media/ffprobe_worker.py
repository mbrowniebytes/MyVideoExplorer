from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QWidget

from MyVideoExplorer.db import db_query
from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.models.ffprobe_stats import FfprobeStats
from MyVideoExplorer.settings.settings_media_db import get_media_db_filename
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_type import FileUtilType
from MyVideoExplorer.utils.media.ffprobe_util import FfprobeUtil

logger = logging.getLogger(__name__)


class FfprobeWorker(QThread):
    """Background thread that runs ffprobe on video files sequentially."""

    error = Signal(str)
    progress_init = Signal(int)  # total files to scan
    progress_updated = Signal(int, str)  # current file index (1-based), file name
    progress_stage = Signal(str)  # stage label
    stats_updated = Signal(str, object)  # media config label, ffprobe stats
    scan_summary = Signal(int, int, int)  # successful, skipped, failed files

    def __init__(
        self,
        ffmpeg_folder: str,
        media_config: dict[str, Any],
        scan_new_only: bool,
        file_util: FileUtil,
        parent: QWidget | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        super().__init__(parent)
        self.ffmpeg_folder = ffmpeg_folder
        self.media_config = media_config
        self.scan_new_only = scan_new_only
        self.file_util = file_util
        self.db_service = db_service

    def _get_db_path(self) -> str:
        """Compute the media database path from the config label."""
        return get_media_db_filename(self.media_config.get("label", ""))

    def run(self) -> None:
        logger.info(
            "FfprobeWorker started for media config: %s", self.media_config.get("label")
        )
        try:
            if self.isInterruptionRequested():
                self.progress_stage.emit("Scan cancelled")
                return
            db_path = self._get_db_path()
            logger.info("Database path: %s", db_path)

            # Ensure migrations are applied
            try:
                migration = (
                    DbMigrations(db_path, db_service=self.db_service)
                    if self.db_service is not None
                    else DbMigrations(db_path)
                )
                migration.run_migrations()
                logger.info("DB migrations applied for %s", db_path)
            except Exception as exc:
                logger.exception("Failed to run DB migrations for %s", db_path)
                self.error.emit(f"Database migration failed: {exc}")
                return

            # Query all video files from media_file table
            video_exts = list(FileUtilType.VIDEO_EXTS)
            files_to_scan: list[tuple[int, str]] = []

            try:
                connection = (
                    self.db_service.connect(db_path)
                    if self.db_service is not None
                    else duckdb.connect(db_path, read_only=False)
                )
                with connection as con:
                    rows = con.execute(
                        db_query.DbQuery.MediaFile.SELECT_VIDEO_FILES,
                        (video_exts,),
                    ).fetchall()
                    files_to_scan = [(row[0], row[1]) for row in rows]
                logger.info("Found %d video files to scan", len(files_to_scan))
            except Exception as exc:
                logger.exception("Failed to query video files from %s", db_path)
                self.error.emit(f"Failed to query video files: {exc}")
                return

            if not files_to_scan:
                self.progress_init.emit(0)
                self.progress_stage.emit("No video files found")
                return

            # Filter by scan mode
            if self.scan_new_only:
                try:
                    ff_util = (
                        FfprobeUtil(
                            self.ffmpeg_folder, db_path, db_service=self.db_service
                        )
                        if self.db_service is not None
                        else FfprobeUtil(self.ffmpeg_folder, db_path)
                    )
                    scanned_ids = ff_util.get_scanned_file_ids()
                    logger.info(
                        "Already scanned %d files, filtering...", len(scanned_ids)
                    )
                except Exception as exc:
                    logger.exception("Failed to get scanned file IDs from %s", db_path)
                    self.error.emit(f"Failed to check scanned files: {exc}")
                    return
                files_to_scan = [
                    (fid, fpath)
                    for fid, fpath in files_to_scan
                    if fid not in scanned_ids
                ]
                if not files_to_scan:
                    self.progress_init.emit(0)
                    self.progress_stage.emit("All files already scanned")
                    return

            total = len(files_to_scan)
            logger.info("Starting scan of %d files", total)
            self.progress_init.emit(total)
            self.progress_stage.emit("Probing video files with ffprobe…")

            try:
                ff_util = (
                    FfprobeUtil(self.ffmpeg_folder, db_path, db_service=self.db_service)
                    if self.db_service is not None
                    else FfprobeUtil(self.ffmpeg_folder, db_path)
                )
                logger.info(
                    "FfprobeUtil initialized with ffprobe at: %s", ff_util.ffprobe_path
                )
            except Exception as exc:
                logger.exception("Failed to initialize FfprobeUtil for %s", db_path)
                self.error.emit(f"Failed to initialize ffprobe: {exc}")
                return

            successful = 0
            skipped = 0
            failed = 0
            video_streams = 0
            audio_streams = 0
            subtitle_streams = 0

            for i, (file_id, file_path) in enumerate(files_to_scan, start=1):
                if self.isInterruptionRequested():
                    logger.info("ffprobe scan cancelled at file %d/%d", i, total)
                    self.progress_stage.emit("Scan cancelled")
                    return

                file_name = Path(file_path).name
                self.progress_updated.emit(i, file_name)

                # Check file still exists
                if not Path(file_path).is_file():
                    logger.warning("File not found, skipping: %s", file_path)
                    skipped += 1
                    continue

                try:
                    logger.info("Processing file %d/%d: %s", i, total, file_name)
                    probe_data = ff_util.probe_file(
                        file_path, self.isInterruptionRequested
                    )
                    if self.isInterruptionRequested():
                        self.progress_stage.emit("Scan cancelled")
                        return
                    if probe_data is None:
                        failed += 1
                        self.error.emit(f"ffprobe failed for {file_name}")
                        continue

                    ff_util.save_probe_result(file_id, probe_data)
                    logger.debug("Probe result saved for %s", file_name)
                except Exception as exc:
                    failed += 1
                    logger.exception(
                        "Failed to probe or save result for %s",
                        file_path,
                    )
                    self.error.emit(f"Failed to process {file_name}: {exc}")
                    continue

                successful += 1
                for stream in probe_data.get("streams", []):
                    if not isinstance(stream, dict):
                        continue
                    if stream.get("codec_type") == "video":
                        video_streams += 1
                    elif stream.get("codec_type") == "audio":
                        audio_streams += 1
                    elif stream.get("codec_type") == "subtitle":
                        subtitle_streams += 1
                stats = FfprobeStats(
                    successful,
                    video_streams,
                    audio_streams,
                    subtitle_streams,
                    datetime.now().astimezone(),
                )
                self.stats_updated.emit(str(self.media_config.get("label", "")), stats)
                if self.isInterruptionRequested():
                    self.progress_stage.emit("Scan cancelled")
                    return

            self.progress_stage.emit("Scan complete")
            self.progress_updated.emit(total, "Done")
            self.scan_summary.emit(successful, skipped, failed)
            logger.info("FfprobeWorker completed successfully")

        except Exception as exc:
            logger.exception("ffprobe worker failed with unhandled exception")
            self.error.emit(f"ffprobe scan failed: {exc}")
