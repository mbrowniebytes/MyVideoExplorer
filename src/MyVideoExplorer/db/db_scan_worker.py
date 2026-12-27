from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from time import sleep
from typing import Any

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.app.app_environment import IS_DEVELOPMENT
from MyVideoExplorer.db.db_backup import backup_database
from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.lang.lang_loader import LangLoader
from MyVideoExplorer.settings.settings_media_db import get_media_db_filename
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_type import FileUtilType
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


class ScanWorker(QThread):
    scan_completed = Signal()
    cancelled = Signal()
    error = Signal(str)
    progress_init = Signal(int)
    progress_updated = Signal(int)
    progress_stage = Signal(str)
    STALL_CHECK_INTERVAL = 100

    def __init__(
        self,
        media_config: dict[str, Any],
        file_util: FileUtil,
        nfo_util: NfoParseUtil,
        scan_new_only: bool = False,
        db_service: MediaDatabaseService | None = None,
    ):
        super().__init__()
        self.media_config = media_config
        self.file_util = file_util
        self.nfo_util = nfo_util
        self.scan_new_only = scan_new_only
        self.db_service = db_service
        self.lang = LangLoader.get_lang("en")

    @staticmethod
    def _format_error(exc: BaseException) -> str:
        details = str(exc).strip()
        if not details:
            return "The scan could not be saved to the database."
        cleaned = details.replace("\n", " ")
        if "permission" in cleaned.lower():
            return (
                "The scan could not be completed because a folder or database file is not accessible. "
                f"Please check permissions. Details: {cleaned}"
            )
        if "no such file" in cleaned.lower() or "not found" in cleaned.lower():
            return (
                "The selected media folder could not be found or is no longer available. "
                f"Details: {cleaned}"
            )
        return (
            "The scan could not be saved to the database. "
            f"Please check the media name, folder path, and database permissions. Details: {cleaned}"
        )

    def _backup_db(self, db_path: str) -> None:
        backup_database(db_path)

    def run(self):
        try:
            if self.isInterruptionRequested():
                self.cancelled.emit()
                return
            # Scan folder
            new_results = []
            media_path = self.file_util.path_utils.normalize_path(
                self.media_config.get("path", "")
            )
            db_path = self._get_db_path()
            db_util = None
            known_paths: set[str] = set()
            discovered_file_paths: list[str] = []
            if self.scan_new_only:
                if db_path == "":
                    raise ValueError(
                        "The media name is empty or contains no valid characters for database storage."
                    )
                if not media_path or not Path(media_path).is_dir():
                    raise FileNotFoundError(f"Media folder not found: {media_path}")
                if Path(db_path).exists():
                    db_util = DbScanUtil(db_path, self.file_util.path_utils)
                    known_paths = db_util.get_media_file_paths(media_path)

            self.progress_init.emit(100)
            self.progress_stage.emit(
                self.lang.scan_progress["scanning_media_subfolders"]
            )

            # Count all folders for progress bar
            total_folders = 0
            media_path_obj = Path(media_path)
            if media_path_obj.is_dir():
                for count, entry in enumerate(media_path_obj.rglob("*"), start=1):
                    if self.isInterruptionRequested():
                        self.cancelled.emit()
                        return
                    if entry.is_dir():
                        total_folders += 1
                    if count % self.STALL_CHECK_INTERVAL == 0:
                        self.progress_updated.emit(0)

            stats = {
                "media_path": media_path,
                "subfolders_count": 0,
                "files_count": 0,
                "images_count": 0,
                "videos_count": 0,
                "nfo_count": 0,
                "other_count": 0,
                "last_scanned": dt.datetime.now(dt.UTC),
            }

            progress = 0
            if media_path and Path(media_path).is_dir():
                folder_steps = max(total_folders, 1)

                def raise_walk_error(error: OSError) -> None:
                    raise error

                for root, dirs, files in os.walk(media_path, onerror=raise_walk_error):
                    if self.isInterruptionRequested():
                        self.cancelled.emit()
                        return
                    stats["subfolders_count"] += len(dirs)
                    stats["files_count"] += len(files)

                    # Update scan progress until 75% then transition to DB save.
                    progress += 1
                    scan_progress = min(75, int((progress / folder_steps) * 75))
                    self.progress_updated.emit(scan_progress)

                    for file_index, file in enumerate(files, start=1):
                        if self.isInterruptionRequested():
                            self.cancelled.emit()
                            return
                        if file_index % self.STALL_CHECK_INTERVAL == 0:
                            self.progress_updated.emit(scan_progress)

                        # dev test large qty folders
                        if IS_DEVELOPMENT:
                            sleep(0.011)

                        file_path_obj = Path(root) / file
                        ext = file_path_obj.suffix.lower()
                        if ext in FileUtilType.VIDEO_EXTS:
                            stats["videos_count"] += 1
                            file_path = self.file_util.path_utils.normalize_path(
                                file_path_obj
                            )
                            discovered_file_paths.append(file_path)

                            if file_path not in known_paths:
                                # Find NFO in the same directory as the video
                                nfo_path = self.file_util.find_nfo_in_list(root, files)
                                metadata = None
                                if nfo_path:
                                    metadata = self.nfo_util.parse_nfo_file(nfo_path)
                                new_results.append(
                                    {"file_path": file_path, "metadata": metadata}
                                )
                        elif ext in FileUtilType.NFO_EXTS:
                            stats["nfo_count"] += 1
                        elif ext in FileUtilType.IMAGE_EXTS:
                            stats["images_count"] += 1
                        else:
                            stats["other_count"] += 1

            if self.isInterruptionRequested():
                self.cancelled.emit()
                return

            # Save to DB
            if db_path == "":
                raise ValueError(
                    "The media name is empty or contains no valid characters for database storage."
                )
            if not media_path or not Path(media_path).is_dir():
                raise FileNotFoundError(f"Media folder not found: {media_path}")

            self.progress_stage.emit(self.lang.scan_progress["saving_media_data"])
            self.progress_updated.emit(75)
            self._backup_db(db_path)

            def on_db_progress(pct: int, label: str):
                if self.isInterruptionRequested():
                    raise InterruptedError("Media scan was cancelled after a stall.")
                self.progress_stage.emit(label)
                self.progress_updated.emit(
                    min(100, max(75, int(75 + (pct / 100) * 25)))
                )

            if db_util is None:
                db_util = (
                    DbScanUtil(
                        db_path,
                        self.file_util.path_utils,
                        db_service=self.db_service,
                    )
                    if self.db_service is not None
                    else DbScanUtil(db_path, self.file_util.path_utils)
                )
            db_util.save_media(
                new_results,
                media_path,
                progress_callback=lambda pct, label: on_db_progress(pct, label),
                stats=stats,
                require_files=True,
                discovered_file_paths=(
                    discovered_file_paths if self.scan_new_only else None
                ),
            )
            self.progress_updated.emit(100)
        except InterruptedError:
            self.cancelled.emit()
            return
        except Exception as exc:  # noqa: BLE001 - worker boundary, surfaced via UI dialog
            self.error.emit(self._format_error(exc))
        finally:
            self.scan_completed.emit()

    def _get_db_path(self):
        # Single source of truth for media DB naming lives in the db domain layer.
        return get_media_db_filename(self.media_config.get("label", ""))
