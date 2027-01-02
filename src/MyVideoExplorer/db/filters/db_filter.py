from __future__ import annotations

import logging
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from typing import Any

from MyVideoExplorer.db.filters.filter_query_builder import FilterQueryBuilder
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.file_util_type import FileUtilType
from MyVideoExplorer.utils.filesystem.folder_hierarchy import (
    build_folder_rows,
    merge_folder_rows,
)
from MyVideoExplorer.utils.filtering.filter_criteria_value import (
    FilterCriterion,
    validate_filter_criteria,
)

logger = logging.getLogger(__name__)


class DbFilter:
    """High-performance database-backed filtering using DuckDB vectorized execution."""

    def __init__(
        self,
        settings_state: Any,
        path_utils: FileUtils | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        self.settings_state = settings_state
        self.path_utils = path_utils or FileUtils()
        self.db_service = db_service or MediaDatabaseService(self.path_utils)
        self._query_builder = FilterQueryBuilder()

    @staticmethod
    def _normalize_path(path: str) -> str:
        return FileUtils.path_identity(path)

    @staticmethod
    def _is_same_or_descendant(path: str, root: str) -> bool:
        return FileUtils.is_same_or_descendant(path, root)

    def build_query(
        self,
        filters: Sequence[FilterCriterion],
        *,
        include_video_fields: bool = False,
    ) -> tuple[str, list[Any]]:
        """Construct a parameterized DuckDB SQL query from filter table criteria."""
        return self._query_builder.build_query(
            filters, include_video_fields=include_video_fields
        )

    def count_filtered_media_folders(
        self,
        filters: Sequence[FilterCriterion],
        cancellation: QueryCancellation | None = None,
    ) -> dict[str, int]:
        """Count filtered folder rows independently in each configured media DB."""
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        validate_filter_criteria(filters)
        media_filters: set[str] = set()
        criteria = []
        for filter_item in filters:
            if str(filter_item.get("filter", "")).strip().casefold() != "media":
                criteria.append(filter_item)
                continue
            value = filter_item.get("value")
            values = value if isinstance(value, (list, tuple, set)) else [value]
            media_filters.update(
                self._normalize_path(str(path)) for path in values if path
            )

        match_sql, match_params = self.build_query(criteria)
        counts: dict[str, int] = {}

        for config in getattr(self.settings_state, "media_configs", []) or []:
            if cancellation is not None:
                cancellation.raise_if_cancelled()
            configured_root = str(config.get("path", ""))
            media_folder = self.path_utils.normalize_path(configured_root)
            root = self.path_utils.path_identity(media_folder)
            if not media_folder:
                continue
            counts[root] = 0

            if media_filters and not any(
                self._is_same_or_descendant(root, media_root)
                or self._is_same_or_descendant(media_root, root)
                for media_root in media_filters
            ):
                continue

            db_path = self.settings_state.get_db_path(config)
            normalized_db_path = self.path_utils.normalize_path(db_path)
            if not Path(normalized_db_path).is_file():
                continue

            with self.db_service.connect(normalized_db_path) as connection:
                try:
                    connection_scope = (
                        cancellation.register_connection(connection)
                        if cancellation is not None
                        else nullcontext()
                    )
                    with connection_scope:
                        rows = connection.execute(match_sql, match_params).fetchall()
                except Exception:
                    logger.exception(
                        "DbFilter media-folder count query failed on %s",
                        normalized_db_path,
                    )
                    raise

            matched_folders: set[str] = set()
            for (file_path,) in rows:
                if not file_path:
                    continue
                normalized_file_path = self.path_utils.normalize_path(file_path)
                normalized_file_fold = self._normalize_path(normalized_file_path)
                if not self._is_same_or_descendant(normalized_file_fold, root):
                    continue
                if media_filters and not any(
                    self._is_same_or_descendant(normalized_file_fold, media_root)
                    for media_root in media_filters
                ):
                    continue
                matched_folders.update(
                    self.path_utils.path_identity(folder.full_path)
                    for folder in build_folder_rows(
                        normalized_file_path, configured_root
                    )
                )
            counts[root] = len(matched_folders)

        return counts

    def validate_media_databases(
        self,
        filters: Sequence[FilterCriterion],
        selected_folders: list[str] | None = None,
    ) -> None:
        """Reject refreshes that would omit a configured, in-scope library."""
        media_filters: set[str] = set()
        for filter_item in filters:
            if str(filter_item.get("filter", "")).strip().casefold() != "media":
                continue
            value = filter_item.get("value")
            values = value if isinstance(value, (list, tuple, set)) else [value]
            media_filters.update(
                self._normalize_path(str(path)) for path in values if path
            )

        selected_roots = {
            self._normalize_path(path) for path in selected_folders or [] if path
        }
        for config in getattr(self.settings_state, "media_configs", []) or []:
            configured_root = str(config.get("path", ""))
            root = self._normalize_path(configured_root)
            if not root:
                raise RuntimeError("A configured media database has no media root.")
            if selected_roots and root not in selected_roots:
                continue
            if media_filters and not any(
                self._is_same_or_descendant(root, media_root)
                or self._is_same_or_descendant(media_root, root)
                for media_root in media_filters
            ):
                continue

            db_path = self.settings_state.get_db_path(config)
            normalized_db_path = self.path_utils.normalize_path(db_path)
            if not Path(normalized_db_path).is_file():
                raise FileNotFoundError(
                    f"Media database does not exist: {normalized_db_path}"
                )

    def filter(
        self,
        filters: Sequence[FilterCriterion],
        selected_folders: list[str] | None = None,
        cancellation: QueryCancellation | None = None,
    ) -> list[FileUtilModel]:
        """Execute filter query against configured media databases and return matching directory models."""
        filter_started = perf_counter()
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        self.validate_media_databases(filters, selected_folders)
        # Extract any active media filters
        media_filters: set[str] = set()
        for f in filters:
            if str(f.get("filter", "")).strip().casefold() == "media":
                val = f.get("value")
                if isinstance(val, (list, tuple, set)):
                    for v in val:
                        norm = self._normalize_path(str(v))
                        if norm:
                            media_filters.add(norm)
                elif val:
                    norm = self._normalize_path(str(val))
                    if norm:
                        media_filters.add(norm)

        normalized_selected: set[str] = set()
        if selected_folders:
            normalized_selected = {
                self._normalize_path(str(p)) for p in selected_folders if p
            }

        sql, parameters = self.build_query(filters)
        folder_items: list[FileUtilModel] = []
        visited_dbs: set[tuple[str, str]] = set()
        folders_by_root: dict[str, dict[str, FileUtilModel]] = {}

        media_configs = getattr(self.settings_state, "media_configs", []) or []
        for config in media_configs:
            if cancellation is not None:
                cancellation.raise_if_cancelled()
            configured_root = str(config.get("path", ""))
            cfg_path = self._normalize_path(configured_root)

            # Skip if explicitly filtered by selected_folders
            if normalized_selected and cfg_path not in normalized_selected:
                continue

            # Skip if filtered by media buttons
            if media_filters and not any(
                self._is_same_or_descendant(cfg_path, media_root)
                or self._is_same_or_descendant(media_root, cfg_path)
                for media_root in media_filters
            ):
                continue

            db_path = None
            if hasattr(self.settings_state, "get_db_path"):
                db_path = self.settings_state.get_db_path(config)

            if (
                not db_path
                or not Path(self.path_utils.normalize_path(db_path)).is_file()
            ):
                continue

            db_path_posix = self.path_utils.normalize_path(db_path)
            resolved_db = self.path_utils.path_identity(
                self.path_utils.resolve_path(db_path)
            )
            db_root_key = (resolved_db, cfg_path)
            if db_root_key in visited_dbs:
                continue
            visited_dbs.add(db_root_key)

            with self.db_service.connect(db_path_posix) as connection:
                try:
                    connection_scope = (
                        cancellation.register_connection(connection)
                        if cancellation is not None
                        else nullcontext()
                    )
                    with connection_scope:
                        query_started = perf_counter()
                        rows = connection.execute(sql, parameters).fetchall()
                        logger.debug(
                            "DbFilter folder SQL query: db=%s rows=%d elapsed_ms=%.3f",
                            db_path_posix,
                            len(rows),
                            (perf_counter() - query_started) * 1000,
                        )
                        if cancellation is not None:
                            cancellation.raise_if_cancelled()
                except Exception:
                    if cancellation is None or not cancellation.cancelled:
                        logger.exception("DbFilter query failed on %s", db_path_posix)
                    raise

            folders_by_path = folders_by_root.setdefault(cfg_path, {})
            for (file_path,) in rows:
                if cancellation is not None:
                    cancellation.raise_if_cancelled()
                if not file_path:
                    continue
                normalized_file_path = self.path_utils.normalize_path(file_path)
                normalized_file_fold = self._normalize_path(normalized_file_path)
                if media_filters and not any(
                    self._is_same_or_descendant(normalized_file_fold, media_root)
                    for media_root in media_filters
                ):
                    continue
                if cfg_path and not self._is_same_or_descendant(
                    normalized_file_fold, cfg_path
                ):
                    continue
                merge_folder_rows(
                    folder_items,
                    folders_by_path,
                    build_folder_rows(normalized_file_path, configured_root),
                )

        if cancellation is not None:
            cancellation.raise_if_cancelled()
        results = sorted(
            folder_items,
            key=lambda item: (item.full_path.casefold(), item.full_path),
        )
        logger.debug(
            "DbFilter folder filtering complete: folders=%d elapsed_ms=%.3f",
            len(results),
            (perf_counter() - filter_started) * 1000,
        )
        return results

    def matching_videos(
        self,
        filters: Sequence[FilterCriterion],
        sort_option: str = "default",
        cancellation: QueryCancellation | None = None,
    ) -> list[dict[str, Any]]:
        """Return matching video records with stable per-library identity."""
        matching_started = perf_counter()
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        self.validate_media_databases(filters)
        media_filters: set[str] = set()
        criteria: list[FilterCriterion] = []
        for filter_item in filters:
            if str(filter_item.get("filter", "")).strip().casefold() != "media":
                criteria.append(filter_item)
                continue
            value = filter_item.get("value")
            values = value if isinstance(value, (list, tuple, set)) else [value]
            media_filters.update(
                self._normalize_path(str(path)) for path in values if path
            )

        match_sql, match_params = self.build_query(criteria, include_video_fields=True)
        matches: list[dict[str, Any]] = []
        seen_databases: set[tuple[str, str]] = set()

        for config in getattr(self.settings_state, "media_configs", []) or []:
            if cancellation is not None:
                cancellation.raise_if_cancelled()
            configured_root = str(config.get("path", ""))
            media_folder = self.path_utils.normalize_path(configured_root)
            root = self.path_utils.path_identity(media_folder)
            if not media_folder:
                continue
            if media_filters and not any(
                self._is_same_or_descendant(root, media_root)
                or self._is_same_or_descendant(media_root, root)
                for media_root in media_filters
            ):
                continue

            db_path = self.settings_state.get_db_path(config)
            normalized_db_path = self.path_utils.normalize_path(db_path)
            if not Path(normalized_db_path).is_file():
                continue
            resolved_db = self.path_utils.path_identity(
                self.path_utils.resolve_path(db_path)
            )
            db_key = (resolved_db, root)
            if db_key in seen_databases:
                continue
            seen_databases.add(db_key)

            with self.db_service.connect(normalized_db_path) as connection:
                try:
                    connection_scope = (
                        cancellation.register_connection(connection)
                        if cancellation is not None
                        else nullcontext()
                    )
                    with connection_scope:
                        record_query_started = perf_counter()
                        records = connection.execute(match_sql, match_params).fetchall()
                        logger.debug(
                            "DbFilter matching-video full-record query: db=%s "
                            "records=%d elapsed_ms=%.3f",
                            normalized_db_path,
                            len(records),
                            (perf_counter() - record_query_started) * 1000,
                        )
                except Exception:
                    if cancellation is None or not cancellation.cancelled:
                        logger.exception(
                            "DbFilter matching-video query failed on %s",
                            normalized_db_path,
                        )
                    raise

            configured_root_path = Path(self.path_utils.normalize_path(configured_root))
            record_processing_started = perf_counter()
            matches_before_records = len(matches)
            in_scope_records = 0
            for media_id, file_path, title, last_played, qty_played in records:
                if cancellation is not None:
                    cancellation.raise_if_cancelled()
                if not file_path:
                    continue
                normalized_file_path = self.path_utils.normalize_path(str(file_path))
                file_path_identity = self.path_utils.path_identity(normalized_file_path)
                if not self._is_same_or_descendant(file_path_identity, root):
                    continue
                if media_filters and not any(
                    self._is_same_or_descendant(file_path_identity, media_root)
                    for media_root in media_filters
                ):
                    continue
                in_scope_records += 1
                if (
                    media_id is None
                    or Path(normalized_file_path).suffix.casefold()
                    not in FileUtilType.VIDEO_EXTS
                ):
                    continue
                try:
                    relative_path = Path(normalized_file_path).relative_to(
                        configured_root_path
                    )
                except ValueError:
                    continue
                matches.append(
                    {
                        "media_folder": media_folder,
                        "media_id": int(media_id),
                        "rel_path": self.path_utils.normalize_path(relative_path),
                        "file_path": normalized_file_path,
                        "title": title or Path(normalized_file_path).stem,
                        "last_played": last_played,
                        "qty_played": int(qty_played or 0),
                        "status": "exists",
                    }
                )
            logger.debug(
                "DbFilter matching-video record processing: records=%d "
                "in_scope_records=%d videos=%d elapsed_ms=%.3f",
                len(records),
                in_scope_records,
                len(matches) - matches_before_records,
                (perf_counter() - record_processing_started) * 1000,
            )

        if cancellation is not None:
            cancellation.raise_if_cancelled()
        sort_started = perf_counter()
        if sort_option == "a_z":
            matches.sort(
                key=lambda row: (
                    str(row["title"]).casefold(),
                    str(row["file_path"]).casefold(),
                )
            )
        elif sort_option == "z_a":
            matches.sort(
                key=lambda row: (
                    str(row["title"]).casefold(),
                    str(row["file_path"]).casefold(),
                ),
                reverse=True,
            )
        elif sort_option == "last_played":
            matches.sort(
                key=lambda row: (
                    str(row["title"]).casefold(),
                    str(row["file_path"]).casefold(),
                )
            )
            matches.sort(
                key=lambda row: (
                    row["last_played"] is not None,
                    str(row["last_played"] or ""),
                ),
                reverse=True,
            )
        elif sort_option == "qty_played":
            matches.sort(
                key=lambda row: (
                    str(row["title"]).casefold(),
                    str(row["file_path"]).casefold(),
                )
            )
            matches.sort(
                key=lambda row: int(row["qty_played"]),
                reverse=True,
            )
        else:
            matches.sort(key=lambda row: str(row["file_path"]).casefold())
        logger.debug(
            "DbFilter matching-video Python sort: sort_option=%s videos=%d "
            "elapsed_ms=%.3f",
            sort_option,
            len(matches),
            (perf_counter() - sort_started) * 1000,
        )
        logger.debug(
            "DbFilter matching-videos complete: videos=%d elapsed_ms=%.3f",
            len(matches),
            (perf_counter() - matching_started) * 1000,
        )
        return matches
