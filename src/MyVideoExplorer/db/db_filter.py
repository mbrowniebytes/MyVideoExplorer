from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Sequence
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any

import duckdb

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
    decode_custom_filter_value,
    decode_tag_filter_value,
    parse_last_played_filter_value,
    parse_qty_filter_value,
    sql_operator,
    tag_filter_requires_all_exact,
    validate_filter_criteria,
)

logger = logging.getLogger(__name__)


class DbFilter:
    """High-performance database-backed filtering using DuckDB vectorized execution."""

    def __init__(
        self, settings_state: Any, path_utils: FileUtils | None = None
    ) -> None:
        self.settings_state = settings_state
        self.path_utils = path_utils or FileUtils()

    @staticmethod
    def _build_last_played_condition(
        value: str,
    ) -> tuple[str, list[Any]] | None:
        """Build a SQL condition for last_played date filtering.

        Supports preset keys (never, yesterday, last_week, last_month, last_year)
        and custom format: custom|<op>|<date>.
        """
        if not value:
            return None

        today = datetime.now(UTC).date()

        criterion = parse_last_played_filter_value(value)
        if criterion is None:
            return None

        if criterion.preset == "never":
            return "last_played IS NULL", []
        if criterion.preset == "yesterday":
            y = today - timedelta(days=1)
            return "last_played = ?", [y]
        if criterion.preset == "last_week":
            start = today - timedelta(days=7)
            return "last_played >= ? AND last_played <= ?", [start, today]
        if criterion.preset == "last_month":
            # Previous calendar month: 1st to last day
            first_of_this = today.replace(day=1)
            last_of_prev = first_of_this - timedelta(days=1)
            first_of_prev = last_of_prev.replace(day=1)
            return "last_played >= ? AND last_played <= ?", [
                first_of_prev,
                last_of_prev,
            ]
        if criterion.preset == "last_year":
            # Previous calendar year: Jan 1 to Dec 31
            prev_year = today.year - 1
            start = date(prev_year, 1, 1)
            end = date(prev_year, 12, 31)
            return "last_played >= ? AND last_played <= ?", [start, end]
        if criterion.operator is not None and criterion.value is not None:
            return f"last_played {sql_operator(criterion.operator)} ?", [
                criterion.value
            ]
        return None

    @staticmethod
    def _build_qty_played_condition(
        value: str,
    ) -> tuple[str, list[Any]] | None:
        """Build a SQL condition for qty_played filtering.

        Supports preset keys (0, 1, 2, 3, 5, <12, <50, <100, >100)
        and custom format: custom|<op>|<number>.
        """
        if not value:
            return None

        criterion = parse_qty_filter_value(value)
        if criterion is None:
            return None
        return (
            f"coalesce(qty_played, 0) {sql_operator(criterion.operator)} ?",
            [criterion.value],
        )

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
        validate_filter_criteria(filters)
        grouped: dict[str, list[Any]] = defaultdict(list)
        for f in filters:
            ftype = str(f.get("filter", "")).strip().casefold()
            fval = f.get("value")
            if fval is None or ftype in {"", "media"}:
                continue
            grouped[ftype].append(fval)

        where_groups: list[str] = []
        parameters: list[Any] = []

        for ftype, values in grouped.items():
            type_conditions: list[str] = []
            tag_filter_groups: list[str] = []

            for val in values:
                # Handle lists or comma-separated values for tags/genres
                sub_values: list[str] = []
                if ftype == "tag":
                    sub_values = decode_tag_filter_value(val)
                elif isinstance(val, (list, tuple, set)):
                    sub_values = [str(v).strip() for v in val if str(v).strip()]
                elif isinstance(val, str) and ("," in val or ";" in val):
                    sub_values = [
                        part.strip()
                        for part in val.replace(";", ",").split(",")
                        if part.strip()
                    ]
                else:
                    text_val = str(val).strip()
                    if text_val:
                        sub_values = [text_val]

                # Filter out placeholder texts
                sub_values = [v for v in sub_values if v.casefold() != "- select tag -"]

                if not sub_values and ftype != "year":
                    continue

                if ftype == "folder":
                    for v in sub_values:
                        type_conditions.append(
                            "contains(lower(list_extract(string_split("
                            "replace(file_path, chr(92), '/'), '/'), -2)), ?)"
                        )
                        parameters.append(v.casefold())

                elif ftype == "file":
                    for v in sub_values:
                        type_conditions.append(
                            "contains(lower(list_extract(string_split("
                            "replace(file_path, chr(92), '/'), '/'), -1)), ?)"
                        )
                        parameters.append(v.casefold())

                elif ftype == "title":
                    for v in sub_values:
                        type_conditions.append(
                            "contains(lower(coalesce(title, '')), ?)"
                        )
                        parameters.append(v.casefold())

                elif ftype == "genre":
                    for v in sub_values:
                        type_conditions.append(
                            "EXISTS (SELECT 1 FROM unnest(coalesce(genres, [])) AS g(val) "
                            "WHERE lower(g.val) = ? OR contains(lower(g.val), ?))"
                        )
                        parameters.append(v.casefold())
                        parameters.append(v.casefold())

                elif ftype == "tag":
                    tag_conditions: list[str] = []
                    exact_match = tag_filter_requires_all_exact(val)
                    for v in sub_values:
                        if exact_match:
                            tag_conditions.append(
                                "EXISTS (SELECT 1 FROM unnest("
                                "list_concat(coalesce(tags, []), coalesce(user_tags, []))"
                                ") AS t(val) WHERE lower(t.val) = ?)"
                            )
                            parameters.append(v.casefold())
                        else:
                            tag_conditions.append(
                                "EXISTS (SELECT 1 FROM unnest("
                                "list_concat(coalesce(tags, []), coalesce(user_tags, []))"
                                ") AS t(val) WHERE lower(t.val) = ? OR contains(lower(t.val), ?))"
                            )
                            parameters.append(v.casefold())
                            parameters.append(v.casefold())
                    if exact_match and tag_conditions:
                        tag_filter_groups.append(f"({' AND '.join(tag_conditions)})")
                    else:
                        tag_filter_groups.extend(tag_conditions)

                elif ftype == "actor":
                    for v in sub_values:
                        type_conditions.append(
                            "EXISTS (SELECT 1 FROM unnest(coalesce(actors, [])) AS a(val) "
                            "WHERE contains(lower(a.val), ?))"
                        )
                        parameters.append(v.casefold())

                elif ftype == "director":
                    for v in sub_values:
                        type_conditions.append(
                            "EXISTS (SELECT 1 FROM unnest(coalesce(directors, [])) AS d(val) "
                            "WHERE contains(lower(d.val), ?))"
                        )
                        parameters.append(v.casefold())

                elif ftype == "year":
                    for v in sub_values or ([val] if val is not None else []):
                        try:
                            text = str(v).strip()
                            custom = decode_custom_filter_value(text)
                            if custom is not None:
                                op = custom.operator
                                year_int = int(custom.value)
                            elif "," not in text:
                                op, year_int = "=", int(text)
                            else:
                                continue
                            type_conditions.append(f"year {sql_operator(op)} ?")
                            parameters.append(year_int)
                        except ValueError:
                            continue

                elif ftype == "nfo":
                    for v in sub_values:
                        type_conditions.append(
                            "("
                            "contains(lower(coalesce(title, '')), ?) OR "
                            "contains(lower(coalesce(plot, '')), ?) OR "
                            "EXISTS (SELECT 1 FROM unnest(coalesce(genres, [])) AS g(val) WHERE contains(lower(g.val), ?)) OR "
                            "EXISTS (SELECT 1 FROM unnest(coalesce(actors, [])) AS a(val) WHERE contains(lower(a.val), ?)) OR "
                            "EXISTS (SELECT 1 FROM unnest(coalesce(directors, [])) AS d(val) WHERE contains(lower(d.val), ?)) OR "
                            "EXISTS (SELECT 1 FROM unnest(list_concat(coalesce(tags, []), coalesce(user_tags, []))) AS t(val) WHERE contains(lower(t.val), ?))"
                            ")"
                        )
                        parameters.extend([v.casefold()] * 6)

                elif ftype == "last played":
                    for v in sub_values or ([val] if val is not None else []):
                        condition = self._build_last_played_condition(str(v))
                        if condition is not None:
                            cond_sql, cond_params = condition
                            type_conditions.append(cond_sql)
                            parameters.extend(cond_params)

                elif ftype == "qty played":
                    for v in sub_values or ([val] if val is not None else []):
                        condition = self._build_qty_played_condition(str(v))
                        if condition is not None:
                            cond_sql, cond_params = condition
                            type_conditions.append(cond_sql)
                            parameters.extend(cond_params)

            if ftype == "tag" and tag_filter_groups:
                # Each filter row is an alternative; exact tags are ANDed within its row.
                where_groups.append(f"({' OR '.join(tag_filter_groups)})")
            elif type_conditions:
                # Disjunction within the same filter category (OR)
                where_groups.append(f"({' OR '.join(type_conditions)})")

        base_sql = (
            "SELECT id, file_path, title, last_played, qty_played FROM media_file"
            if include_video_fields
            else "SELECT file_path FROM media_file"
        )
        if where_groups:
            sql = f"{base_sql} WHERE {' AND '.join(where_groups)}"
        else:
            sql = base_sql

        return sql, parameters

    def count_filtered_media_folders(
        self, filters: Sequence[FilterCriterion]
    ) -> dict[str, int]:
        """Count filtered folder rows independently in each configured media DB."""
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

            connection = duckdb.connect(normalized_db_path, read_only=True)
            try:
                rows = connection.execute(match_sql, match_params).fetchall()
            except Exception:
                logger.exception(
                    "DbFilter media-folder count query failed on %s",
                    normalized_db_path,
                )
                raise
            finally:
                connection.close()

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

            connection = duckdb.connect(db_path_posix)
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
            finally:
                connection.close()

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

            connection = duckdb.connect(normalized_db_path, read_only=True)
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
            finally:
                connection.close()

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
