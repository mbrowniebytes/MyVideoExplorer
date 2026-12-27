from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db import db_migrations, db_query
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.models.ffprobe_stats import FfprobeStats
from MyVideoExplorer.utils.filesystem.file_util import FileUtils

logger = logging.getLogger(__name__)


class FfprobeUtil:
    """Runs ffprobe on video files and stores stream metadata in DuckDB."""

    def __init__(
        self,
        ffmpeg_folder: str,
        db_path: str,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        try:
            self.db_path = FileUtils.normalize_path(db_path)
            self.db_service = db_service
            self.ffprobe_path = self._resolve_ffprobe(ffmpeg_folder)
            self._init_db()
        except Exception:
            logger.exception("Failed to initialize FfprobeUtil for %s", db_path)
            raise

    def _init_db(self) -> None:
        """Ensure the database schema is up to date."""
        try:
            migration = (
                db_migrations.DbMigrations(self.db_path, db_service=self.db_service)
                if self.db_service is not None
                else db_migrations.DbMigrations(self.db_path)
            )
            migration.run_migrations()
        except Exception:
            logger.exception("Failed to run DB migrations for %s", self.db_path)
            raise

    @staticmethod
    def _resolve_ffprobe(folder: str) -> Path:
        """Resolve the ffprobe binary path inside the given folder."""
        base = Path(folder)
        if os.name == "nt":
            return base / "ffprobe.exe"
        return base / "ffprobe"

    def _run_in_transaction(self, operation):
        """Execute *operation* inside a single DuckDB transaction."""
        with self._connect() as con:
            try:
                con.begin()
                result = operation(con)
                con.commit()
                return result
            except Exception:
                con.rollback()
                logger.exception("DuckDB transaction failed for %s", self.db_path)
                raise

    def _connect(self):
        if self.db_service is not None:
            return self.db_service.connect(self.db_path)
        return duckdb.connect(self.db_path, read_only=False)

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def probe_file(
        self,
        file_path: str,
        should_cancel: Callable[[], bool] | None = None,
    ) -> dict[str, Any] | None:
        """Run ffprobe on *file_path* and return the parsed JSON output.

        Returns `None` when ffprobe fails or produces no output.
        """
        try:
            logger.debug(
                "Running ffprobe on: %s using %s", file_path, self.ffprobe_path
            )

            command = [
                str(self.ffprobe_path),
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_streams",
                "-show_format",
                file_path,
            ]
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            deadline = time.monotonic() + 30
            while True:
                if should_cancel is not None and should_cancel():
                    self._terminate_probe_process(process)
                    logger.info("ffprobe cancelled for %s", file_path)
                    return None
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._terminate_probe_process(process)
                    logger.error(
                        "ffprobe timed out after 30s for %s. The process may be hanging.",
                        file_path,
                    )
                    return None
                try:
                    stdout, stderr = process.communicate(timeout=min(0.1, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue

            logger.debug(
                "ffprobe completed for %s (return code %d)",
                file_path,
                process.returncode,
            )

            if process.returncode != 0:
                logger.warning(
                    "ffprobe failed for %s (code %d): %s",
                    file_path,
                    process.returncode,
                    stderr.strip(),
                )
                return None
            output = stdout.strip()
            if not output:
                logger.info("ffprobe returned no output for: %s", file_path)
                return None
            probe_data = json.loads(output)
            self._validate_probe_data(probe_data)
            return probe_data
        except subprocess.SubprocessError:
            logger.exception(
                "ffprobe subprocess error for %s",
                file_path,
            )
            return None
        except FileNotFoundError as exc:
            logger.error(
                "ffprobe binary not found at %s for file %s: %s",
                self.ffprobe_path,
                file_path,
                exc,
            )
            return None
        except json.JSONDecodeError as exc:
            logger.error(
                "ffprobe returned invalid JSON for %s: %s",
                file_path,
                exc,
            )
            return None
        except Exception:
            logger.exception(
                "Unexpected error running ffprobe for %s",
                file_path,
            )
            return None

    @staticmethod
    def _terminate_probe_process(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.communicate(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()

    def save_probe_result(self, media_file_id: int, probe_data: dict[str, Any]) -> None:
        """Parse ffprobe JSON and upsert video/audio/subtitle rows."""
        try:
            streams = self._validate_probe_data(probe_data)
            id_gen = SnowflakeIdGenerator()

            video_rows: list[tuple[Any, ...]] = []
            audio_rows: list[tuple[Any, ...]] = []
            subtitle_rows: list[tuple[Any, ...]] = []

            for stream in streams:
                stype = stream.get("codec_type")
                sindex = stream.get("index", 0)
                tags = stream.get("tags") or {}
                disposition = stream.get("disposition") or {}

                if stype == "video":
                    video_bitrate = self._resolve_video_bitrate(stream, probe_data)
                    video_rows.append(
                        (
                            id_gen.generate(),
                            media_file_id,
                            sindex,
                            stream.get("width"),
                            stream.get("height"),
                            stream.get("codec_name"),
                            stream.get("codec_long_name"),
                            stream.get("profile"),
                            stream.get("pix_fmt"),
                            stream.get("avg_frame_rate") or stream.get("r_frame_rate"),
                            video_bitrate,
                            self._safe_float(stream.get("duration")),
                            stream.get("color_range"),
                            stream.get("color_space"),
                            stream.get("color_transfer"),
                        )
                    )

                elif stype == "audio":
                    audio_bitrate = self._safe_int(stream.get("bit_rate"))
                    audio_rows.append(
                        (
                            id_gen.generate(),
                            media_file_id,
                            sindex,
                            stream.get("codec_name"),
                            stream.get("profile"),
                            stream.get("channels"),
                            stream.get("channel_layout"),
                            self._safe_int(stream.get("sample_rate")),
                            audio_bitrate,
                            tags.get("language"),
                            bool(disposition.get("default", False)),
                            bool(disposition.get("forced", False)),
                        )
                    )

                elif stype == "subtitle":
                    subtitle_rows.append(
                        (
                            id_gen.generate(),
                            media_file_id,
                            sindex,
                            stream.get("codec_name"),
                            tags.get("language"),
                            bool(disposition.get("default", False)),
                            bool(disposition.get("forced", False)),
                            tags.get("title"),
                        )
                    )

            def _upsert(con):
                # Delete old rows for this file first, then insert fresh ones
                con.execute(
                    db_query.DbQuery.FfprobeVideo.DELETE_BY_FILE, (media_file_id,)
                )
                con.execute(
                    db_query.DbQuery.FfprobeAudio.DELETE_BY_FILE, (media_file_id,)
                )
                con.execute(
                    db_query.DbQuery.FfprobeSubtitle.DELETE_BY_FILE, (media_file_id,)
                )

                for row in video_rows:
                    con.execute(db_query.DbQuery.FfprobeVideo.UPSERT, row)
                for row in audio_rows:
                    con.execute(db_query.DbQuery.FfprobeAudio.UPSERT, row)
                for row in subtitle_rows:
                    con.execute(db_query.DbQuery.FfprobeSubtitle.UPSERT, row)
                con.execute(
                    "UPDATE media_file SET ffprobe_scanned_at = CURRENT_TIMESTAMP "
                    "WHERE id = ?",
                    (media_file_id,),
                )

            self._run_in_transaction(_upsert)
        except Exception:
            logger.exception(
                "Failed to save probe result for media_file_id=%d", media_file_id
            )
            raise

    @staticmethod
    def _resolve_video_bitrate(
        stream: dict[str, Any], probe_data: dict[str, Any]
    ) -> int | None:
        """Fill in a missing video stream bitrate from container-level data.

        MKV headers carry no per-stream bitrate, so fall back to:
        1. format.bit_rate minus known audio bitrates (video share)
        2. format.bit_rate (whole-file bitrate)
        3. file size * 8 / duration (computed average)
        """
        bitrate = FfprobeUtil._safe_int(stream.get("bit_rate"))
        if bitrate is not None:
            return bitrate

        video_duration = FfprobeUtil._safe_float(stream.get("duration"))
        fmt = probe_data.get("format") if isinstance(probe_data, dict) else None
        fmt = fmt if isinstance(fmt, dict) else {}
        fmt_bitrate = FfprobeUtil._safe_int(fmt.get("bit_rate"))

        if fmt_bitrate is not None:
            audio_total = 0
            for other in probe_data.get("streams") or []:
                if isinstance(other, dict) and other.get("codec_type") == "audio":
                    audio_br = FfprobeUtil._safe_int(other.get("bit_rate"))
                    if audio_br is not None:
                        audio_total += audio_br
            if audio_total and fmt_bitrate > audio_total:
                return fmt_bitrate - audio_total
            return fmt_bitrate

        file_size = FfprobeUtil._safe_int(fmt.get("size"))
        duration = video_duration or FfprobeUtil._safe_float(fmt.get("duration"))
        if file_size and duration:
            return int(file_size * 8 / duration)
        return None

    @staticmethod
    def _validate_probe_data(probe_data: Any) -> list[dict[str, Any]]:
        """Reject malformed results before they can replace persisted streams."""
        if not isinstance(probe_data, dict):
            raise TypeError("ffprobe result must be a JSON object")
        streams = probe_data.get("streams")
        if not isinstance(streams, list):
            raise TypeError("ffprobe result must contain a streams array")
        for index, stream in enumerate(streams):
            if not isinstance(stream, dict):
                raise TypeError(f"ffprobe stream {index} must be an object")
            codec_type = stream.get("codec_type")
            if not isinstance(codec_type, str) or not codec_type.strip():
                raise ValueError(f"ffprobe stream {index} has no valid codec_type")
            for key in ("tags", "disposition"):
                value = stream.get(key)
                if value is not None and not isinstance(value, dict):
                    raise ValueError(f"ffprobe stream {index} has invalid {key}")
        return streams

    def get_scanned_file_ids(self) -> set[int]:
        """Return media file IDs with a successfully completed probe."""
        try:
            with self._connect() as con:
                rows = con.execute(
                    db_query.DbQuery.FfprobeVideo.SELECT_SCANNED_IDS
                ).fetchall()
            return {row[0] for row in rows}
        except Exception:
            logger.exception("Failed to get scanned file IDs from %s", self.db_path)
            raise

    def get_stats(self) -> FfprobeStats:
        """Return scan counts and the latest update from ffprobe metadata tables."""
        try:
            with self._connect() as con:
                row = con.execute(db_query.DbQuery.FfprobeStats.SELECT).fetchone()
            if row is None:
                raise RuntimeError(f"No ffprobe statistics returned for {self.db_path}")
            return FfprobeStats(*row)
        except Exception:
            logger.exception("Failed to get ffprobe stats from %s", self.db_path)
            raise

    def delete_meta_for_file(self, media_file_id: int) -> None:
        """Remove all ffprobe metadata for a single media file."""

        def _delete(con):
            con.execute(db_query.DbQuery.FfprobeVideo.DELETE_BY_FILE, (media_file_id,))
            con.execute(db_query.DbQuery.FfprobeAudio.DELETE_BY_FILE, (media_file_id,))
            con.execute(
                db_query.DbQuery.FfprobeSubtitle.DELETE_BY_FILE, (media_file_id,)
            )
            con.execute(
                "UPDATE media_file SET ffprobe_scanned_at = NULL WHERE id = ?",
                (media_file_id,),
            )

        self._run_in_transaction(_delete)

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _safe_int(value: Any) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except ValueError, TypeError:
            return None

    @staticmethod
    def _safe_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except ValueError, TypeError:
            return None
