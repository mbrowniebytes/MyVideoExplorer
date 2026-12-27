from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db import db_migrations, db_query
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.models.media_path_stats import MediaPathStats
from MyVideoExplorer.lang.lang_loader import LangLoader
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils

logger = logging.getLogger(__name__)


class DbScanUtil:
    SMALLINT_MIN = -(2**15)
    SMALLINT_MAX = 2**15 - 1
    SCORE_QUANTUM = Decimal("0.01")
    SCORE_MAX = Decimal("99.99")

    def __init__(
        self,
        db_path: str,
        path_utils: FileUtils | None = None,
        db_service: MediaDatabaseService | None = None,
    ):
        self.path_utils = path_utils or FileUtils()
        self.db_path = self.path_utils.normalize_path(db_path)
        self.db_service = db_service
        self.lang = LangLoader.get_lang("en")
        self._init_db()

    def _connect(self):
        if self.db_service is not None:
            return self.db_service.connect(self.db_path)
        return duckdb.connect(self.db_path, read_only=False)

    @staticmethod
    def _normalize_array_value(value: Any) -> list[str] | None:
        if value is None:
            return None

        if isinstance(value, (list, tuple, set)):
            items: list[str] = []
            for item in value:
                if item is None:
                    continue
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

    @staticmethod
    def _normalize_text_value(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _to_int(value: Any, default: int | None = None) -> int | None:
        if value is None or isinstance(value, bool):
            return default
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return default
        try:
            result = int(value)
        except OverflowError, TypeError, ValueError:
            return default
        if isinstance(value, (float, Decimal)) and value != result:
            return default
        return result

    @classmethod
    def _to_smallint(cls, value: Any) -> int | None:
        result = cls._to_int(value)
        if result is None or not cls.SMALLINT_MIN <= result <= cls.SMALLINT_MAX:
            return None
        return result

    @classmethod
    def _to_score(cls, value: Any) -> Decimal | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        try:
            score = Decimal(text)
            if not score.is_finite():
                return None
            score = score.quantize(cls.SCORE_QUANTUM)
        except InvalidOperation, TypeError, ValueError:
            return None
        if abs(score) > cls.SCORE_MAX:
            return None
        return score

    @classmethod
    def _normalize_media_metadata(cls, metadata: Any, file_path: str) -> dict[str, Any]:
        if not isinstance(metadata, dict):
            metadata = {}

        year = cls._to_smallint(metadata.get("year"))
        if year is None or year <= 0:
            year = cls._to_smallint(FileUtil.extract_year_from_path(file_path))

        runtime_minutes = cls._to_int(metadata.get("runtime"), default=0)
        runtime_seconds = (runtime_minutes or 0) * 60
        if not 0 <= runtime_seconds <= cls.SMALLINT_MAX:
            runtime_seconds = 0

        return {
            "year": year,
            "plot": cls._normalize_text_value(metadata.get("plot")),
            "score": cls._to_score(metadata.get("score")),
            "rated": cls._normalize_text_value(metadata.get("rated")),
            "runtime": runtime_seconds,
            "tags": cls._normalize_array_value(metadata.get("tags")),
            "genres": cls._normalize_array_value(metadata.get("genres")),
            "actors": cls._normalize_array_value(metadata.get("actors")),
            "directors": cls._normalize_array_value(metadata.get("directors")),
        }

    def _init_db(self):
        migration = (
            db_migrations.DbMigrations(self.db_path, db_service=self.db_service)
            if self.db_service is not None
            else db_migrations.DbMigrations(self.db_path)
        )
        migration.run_migrations()

    def _run_in_transaction(
        self,
        operation: Callable[[duckdb.DuckDBPyConnection], Any],
    ) -> Any:
        with self._connect() as con:
            with transaction(con, db_name=self.db_path):
                return operation(con)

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
        with self._connect() as con:
            row = con.execute(
                db_query.DbQuery.MediaPathStats.SELECT,
                (self.path_utils.normalize_path(media_path),),
            ).fetchone()
        if row is None:
            return None
        return MediaPathStats(*row)

    def get_media_file_paths(self, media_path: str) -> set[str]:
        normalized_media_path = self.path_utils.normalize_path(media_path)
        with self._connect() as con:
            rows = con.execute(
                "SELECT file_path FROM media_file WHERE media_path = ?",
                (normalized_media_path,),
            ).fetchall()
        return {self.path_utils.normalize_path(row[0]) for row in rows if row[0]}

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
        discovered_file_paths: list[str] | None = None,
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

        paths_to_keep = normalized_file_paths
        if discovered_file_paths is not None:
            paths_to_keep = []
            for file_path in discovered_file_paths:
                if not isinstance(file_path, str) or not file_path:
                    raise ValueError("Every discovered file path must be valid.")
                paths_to_keep.append(self.path_utils.normalize_path(file_path))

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
            current_paths = set(paths_to_keep)
            invalidated_ids = []
            for path, (file_id, old_size, old_mtime) in existing.items():
                changed = False
                if path in file_stats:
                    size, mtime = file_stats[path]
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
                (normalized_media_path, paths_to_keep),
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
                metadata = self._normalize_media_metadata(
                    item.get("metadata"), normalized_file_path
                )

                file_size, file_mtime_ns = file_stats[normalized_file_path]

                data.append(
                    (
                        existing[normalized_file_path][0]
                        if normalized_file_path in existing
                        else id_gen.generate(),
                        normalized_media_path,
                        normalized_file_path,
                        self._normalize_text_value(item.get("type")),
                        Path(normalized_file_path).stem,
                        metadata["year"],
                        metadata["plot"],
                        metadata["score"],
                        metadata["rated"],
                        metadata["runtime"],
                        metadata["tags"],
                        metadata["genres"],
                        metadata["actors"],
                        metadata["directors"],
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
