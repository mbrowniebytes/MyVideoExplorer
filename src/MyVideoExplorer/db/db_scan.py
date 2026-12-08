from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db import db_migrations, db_query
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.models.media_path_stats import MediaPathStats
from MyVideoExplorer.lang.lang_loader import LangLoader
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils

logger = logging.getLogger(__name__)


class DbScanUtil:
    def __init__(self, db_path: str, path_utils: FileUtils | None = None):
        self.path_utils = path_utils or FileUtils()
        self.db_path = self.path_utils.normalize_path(db_path)
        self.lang = LangLoader.get_lang("en")
        self._init_db()

    @staticmethod
    def _normalize_array_value(value: Any) -> list[str] | None:
        if value is None:
            return None

        if isinstance(value, (list, tuple, set)):
            items: list[str] = []
            for item in value:
                if isinstance(item, dict):
                    extracted = (
                        item.get("name")
                        or item.get("title")
                        or item.get("value")
                        or item.get("role")
                    )
                    if extracted is not None:
                        text = str(extracted).strip()
                        if text:
                            items.append(text)
                else:
                    text = str(item).strip()
                    if text:
                        items.append(text)
            return items or None

        if not isinstance(value, str):
            value = str(value)

        text = value.strip()
        if not text:
            return None

        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return DbScanUtil._normalize_array_value(parsed)
            except json.JSONDecodeError:
                pass

        parts = re.split(r"[,;|\n]+", text)
        cleaned = [part.strip() for part in parts if part and part.strip()]
        return cleaned or None

    def _init_db(self):
        db_migrations.DbMigrations(self.db_path).run_migrations()

    def _run_in_transaction(self, operation):
        con = duckdb.connect(self.db_path)
        try:
            con.begin()
            result = operation(con)
            con.commit()
            return result
        except Exception:
            con.rollback()
            logger.exception("DuckDB transaction failed for %s", self.db_path)
            raise
        finally:
            con.close()

    def save_stats(self, stats: dict[str, Any], progress_callback=None):
        if progress_callback is not None:
            progress_callback(0, self.lang.scan_progress["saving_stats"])

        self._run_in_transaction(lambda con: self._save_stats(con, stats))
        if progress_callback is not None:
            progress_callback(100, self.lang.scan_progress["saved_stats"])

    def _save_stats(self, con, stats: dict[str, Any]) -> None:
        con.execute(
            db_query.DbQuery.MediaPathStats.INSERT,
            (
                self.path_utils.normalize_path(stats["media_path"]),
                stats["subfolders_count"],
                stats["files_count"],
                stats["images_count"],
                stats["videos_count"],
                stats["nfo_count"],
                stats["other_count"],
                stats["last_scanned"],
            ),
        )

    def get_stats(self, media_path: str) -> MediaPathStats | None:
        with duckdb.connect(self.db_path) as con:
            row = con.execute(
                db_query.DbQuery.MediaPathStats.SELECT,
                (self.path_utils.normalize_path(media_path),),
            ).fetchone()
        if row is None:
            return None
        return MediaPathStats(*row)

    def delete_stats(self, media_path: str):
        def _delete(con):
            con.execute(
                db_query.DbQuery.MediaPathStats.DELETE,
                (self.path_utils.normalize_path(media_path),),
            )

        self._run_in_transaction(_delete)

    def delete_ffprobe_meta_by_file_id(self, media_file_id: int) -> None:
        """Delete ffprobe metadata rows for a single media file.

        Call this before or after deleting the corresponding `media_file` row
        to avoid orphaned rows in `media_file_video`, `media_file_audio`, and
        `media_file_subtitle`.
        """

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

    def save_media(
        self,
        media_list: list[dict[str, Any]],
        media_path: str,
        progress_callback=None,
        *,
        stats: dict[str, Any] | None = None,
        require_files: bool = False,
    ):
        normalized_media_path = self.path_utils.normalize_path(media_path)
        if (
            stats is not None
            and self.path_utils.normalize_path(stats["media_path"])
            != normalized_media_path
        ):
            raise ValueError("Statistics must belong to the scanned media path.")
        normalized_file_paths: list[str] = []
        for item in media_list:
            file_path = item.get("file_path")
            if not isinstance(file_path, str) or not file_path:
                raise ValueError("Every media record must have a valid file_path.")
            normalized_file_paths.append(self.path_utils.normalize_path(file_path))

        file_stats = {}
        for path in normalized_file_paths:
            try:
                stat = Path(path).stat()
                file_stats[path] = (stat.st_size, stat.st_mtime_ns)
            except OSError:
                if require_files:
                    raise
                file_stats[path] = (None, None)

        def _save(con):
            if progress_callback is not None:
                progress_callback(
                    10, self.lang.scan_progress["cleaning_old_media_records"]
                )
            existing = {
                path: (file_id, size, mtime)
                for file_id, path, size, mtime in con.execute(
                    "SELECT id, file_path, file_size, file_mtime_ns FROM media_file WHERE media_path = ?",
                    (normalized_media_path,),
                ).fetchall()
            }
            current_paths = set(normalized_file_paths)
            invalidated_ids = []
            for path, (file_id, old_size, old_mtime) in existing.items():
                size, mtime = file_stats.get(path, (None, None))
                changed = (
                    size is None
                    or (old_size is not None and size != old_size)
                    or (old_mtime is not None and mtime != old_mtime)
                )
                if path not in current_paths or changed:
                    invalidated_ids.append(file_id)
            if invalidated_ids:
                con.execute(
                    "UPDATE media_file SET ffprobe_scanned_at = NULL "
                    "WHERE id IN (SELECT unnest(?::BIGINT[]))",
                    (invalidated_ids,),
                )
                for table in (
                    "media_file_video",
                    "media_file_audio",
                    "media_file_subtitle",
                ):
                    con.execute(
                        f"DELETE FROM {table} WHERE media_file_id IN (SELECT unnest(?::BIGINT[]))",
                        (invalidated_ids,),
                    )
            con.execute(
                db_query.DbQuery.MediaFile.DELETE_BY_DIR_NOT_IN,
                (normalized_media_path, normalized_file_paths),
            )
            if not media_list and stats is None:
                con.execute(
                    db_query.DbQuery.MediaPathStats.DELETE, (normalized_media_path,)
                )
            if progress_callback is not None:
                progress_callback(25, self.lang.scan_progress["preparing_media_rows"])

            data = []
            id_gen = SnowflakeIdGenerator()
            for item, normalized_file_path in zip(
                media_list, normalized_file_paths, strict=True
            ):
                metadata = item.get("metadata") or {}

                year = metadata.get("year")
                if year == "" or year is None:
                    year = None
                else:
                    try:
                        year = int(year)
                    except ValueError, TypeError:
                        year = None

                if year is None or year <= 0:
                    year = FileUtil.extract_year_from_path(normalized_file_path)

                score = metadata.get("score")
                if isinstance(score, str):
                    score = score.strip() or None

                runtime = metadata.get("runtime")
                if runtime == "" or runtime is None:
                    runtime = 0
                else:
                    try:
                        runtime = int(runtime) * 60
                    except ValueError, TypeError:
                        runtime = 0

                file_size, file_mtime_ns = file_stats[normalized_file_path]

                data.append(
                    (
                        existing[normalized_file_path][0]
                        if normalized_file_path in existing
                        else id_gen.generate(),
                        normalized_media_path,
                        normalized_file_path,
                        item.get("type"),
                        Path(normalized_file_path).stem,
                        year,
                        metadata.get("plot"),
                        score,
                        metadata.get("rated"),
                        runtime,
                        self._normalize_array_value(metadata.get("tags")),
                        self._normalize_array_value(metadata.get("genres")),
                        self._normalize_array_value(metadata.get("actors")),
                        self._normalize_array_value(metadata.get("directors")),
                        file_size,
                        file_mtime_ns,
                    )
                )

            batch_size = 200
            start_percent = 25
            finish_percent = 85
            offset_percent = finish_percent - start_percent
            total_rows = len(data)
            for batch_index in range(0, total_rows, batch_size):
                batch = data[batch_index : batch_index + batch_size]

                con.executemany(db_query.DbQuery.MediaFile.UPSERT_MEDIA, batch)

                if progress_callback is not None:
                    percent = start_percent + int(
                        ((batch_index + len(batch)) / total_rows) * offset_percent
                    )
                    progress_callback(
                        percent, self.lang.scan_progress["saving_media_rows"]
                    )

            if stats is not None:
                if progress_callback is not None:
                    progress_callback(90, self.lang.scan_progress["saving_stats"])
                self._save_stats(con, stats)
            if progress_callback is not None:
                progress_callback(100, self.lang.scan_progress["saved_media_rows"])

        self._run_in_transaction(_save)
