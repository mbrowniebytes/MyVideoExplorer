from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import duckdb

from MyVideoExplorer.db.db_backup import backup_database
from MyVideoExplorer.db.db_filter import DbFilter
from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.db.models.saved_filter import (
    ManualFilterItem,
    SavedFilterRecord,
)
from MyVideoExplorer.tag_cloud.tag_util import validate_name
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FilterCatalogExportRecord:
    name: str
    criteria_json: str
    sort_option: str
    group_name: str | None
    is_system: bool
    is_visible: bool
    manual_items: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class FilterCatalogExportSnapshot:
    filters: tuple[FilterCatalogExportRecord, ...]
    groups: tuple[tuple[int, str, bool], ...]


class FilterExportSnapshotCancelled(Exception):
    """Raised when export snapshot collection is interrupted."""


DEFAULT_FILTER_DB_PATH = Path("db") / "filter_catalog.db"
FILTER_SORT_OPTIONS = {
    "default",
    "manual",
    "a_z",
    "z_a",
    "last_played",
    "qty_played",
}


class _UnsetValue:
    __slots__ = ()


GROUP_ID_UNSET = _UnsetValue()


class DbFilters:
    """Persist saved filters, cached counts, and optional manual video ordering."""

    def __init__(
        self,
        settings_state: Any,
        db_path: Path | str = DEFAULT_FILTER_DB_PATH,
        path_utils: FileUtils | None = None,
    ) -> None:
        self.settings_state = settings_state
        self.db_path = Path(db_path)
        self.path_utils = path_utils or FileUtils()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_filter = DbFilter(settings_state, self.path_utils)
        self._lock = threading.Lock()
        self._initialize()

    def _path_match_sql(self, column: str) -> str:
        return f"lower({column}) = lower(?)" if os.name == "nt" else f"{column} = ?"

    def _path_list_match_sql(self, column: str) -> str:
        if os.name == "nt":
            return f"lower({column}) IN (SELECT lower(unnest(?::VARCHAR[])))"
        return f"{column} IN (SELECT unnest(?::VARCHAR[]))"

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(self.path_utils.normalize_path(self.db_path))

    def _initialize(self) -> None:
        DbMigrations(str(self.db_path), db_type="filter_catalog").run_migrations()

    @staticmethod
    def _serialize_criteria(criteria: Sequence[FilterCriterion]) -> str:
        return json.dumps(criteria, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def _normalize_record(
        record: Mapping[str, Any],
    ) -> tuple[str, list[dict[str, Any]], str]:
        name = str(record.get("name", "")).strip()
        criteria = record.get("filters", [])
        sort_option = str(record.get("sort_option", "default"))
        if not name or not isinstance(criteria, list):
            raise ValueError("Saved filters must have a name and a criteria list.")
        is_valid, error_message = validate_name(name)
        if not is_valid:
            raise ValueError(error_message)
        if sort_option not in FILTER_SORT_OPTIONS:
            raise ValueError(f"Unknown saved-filter sort option: {sort_option}")
        return name, criteria, sort_option

    @staticmethod
    def _normalize_manual_items(
        items: list[dict[str, Any]] | list[ManualFilterItem],
    ) -> list[dict[str, Any]]:
        normalized_items = []
        for item in items:
            media_folder = str(item.get("media_folder", ""))
            rel_path = FileUtils.normalize_path(str(item.get("rel_path", "")))
            media_id = item.get("media_id")
            status = str(item.get("status", "exists"))
            if not media_folder or not rel_path:
                raise ValueError(
                    "Manual filter entries require media_folder and rel_path."
                )
            if status not in {"exists", "missing"}:
                raise ValueError(f"Invalid manual filter entry status: {status}")
            if media_id is None:
                status = "missing"
                effective_media_id = 0
            else:
                effective_media_id = int(media_id)
            normalized_items.append(
                {
                    **item,
                    "media_folder": FileUtils.normalize_path(media_folder),
                    "media_id": effective_media_id,
                    "rel_path": rel_path,
                    "status": status,
                }
            )
        return normalized_items

    @staticmethod
    def _replace_manual_list(
        con: duckdb.DuckDBPyConnection,
        filter_id: int,
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        normalized_items = DbFilters._normalize_manual_items(items)
        con.execute(
            """
            UPDATE filter_manual_list
            SET order_index = -order_index - 1
            WHERE filter_id = ?
            """,
            (filter_id,),
        )
        con.execute("DELETE FROM filter_manual_list WHERE filter_id = ?", (filter_id,))
        for order_index, item in enumerate(normalized_items, start=1):
            con.execute(
                """
                INSERT INTO filter_manual_list
                    (filter_id, order_index, media_folder, media_id, rel_path, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    filter_id,
                    order_index,
                    item["media_folder"],
                    item["media_id"],
                    item["rel_path"],
                    item["status"],
                ),
            )
        return normalized_items

    def _replace_all(
        self, con: duckdb.DuckDBPyConnection, records: list[SavedFilterRecord]
    ) -> None:
        existing_rows = con.execute(
            "SELECT filter_id, name, criteria, folder_counts, total_count, "
            "sort_option, needs_rebuild, group_id, is_system, is_visible, last_modified "
            "FROM media_filters"
        ).fetchall()
        existing: dict[str, dict[str, Any]] = {
            row[1].casefold(): {
                "filter_id": row[0],
                "name": row[1],
                "criteria": json.loads(row[2]),
                "folder_counts": row[3] or {},
                "total_count": row[4],
                "sort_option": row[5],
                "needs_rebuild": row[6],
                "group_id": row[7] if len(row) > 7 else None,
                "is_system": row[8] if len(row) > 8 else False,
                "is_visible": row[9] if len(row) > 9 else True,
                "last_modified": row[10] if len(row) > 10 else None,
            }
            for row in existing_rows
        }

        seen: set[str] = set()
        retained_ids: list[int] = []
        for order, record in enumerate(records):
            name, criteria, sort_option = self._normalize_record(record)
            name_key = name.casefold()
            if name_key in seen:
                raise ValueError(f"Duplicate saved filter name: {name}")
            seen.add(name_key)
            old = existing.get(name_key)
            group_id = (
                record["group_id"]
                if "group_id" in record
                else old.get("group_id")
                if old
                else None
            )
            if group_id is not None:
                group_id = int(group_id)
            is_system = bool(
                record.get("is_system", old.get("is_system", False) if old else False)
            )
            if old and old["is_system"]:
                is_system = True
            is_visible = bool(
                record["is_visible"]
                if "is_visible" in record
                else old.get("is_visible", True)
                if old
                else True
            )
            folder_counts: dict[str, int] = {}
            total_count: int | None = None
            if old and old["criteria"] == criteria:
                folder_counts = cast("dict[str, int]", old["folder_counts"])
                total_count = cast("int | None", old["total_count"])
            filter_id = (
                int(old["filter_id"]) if old else SnowflakeIdGenerator().generate()
            )
            retained_ids.append(filter_id)
            manual_items = record.get("manual_items")
            normalized_manual_items: list[dict[str, Any]] | None = None
            if manual_items is not None and sort_option == "manual":
                if not isinstance(manual_items, list):
                    raise ValueError("Manual filter entries must be a list.")
                normalized_manual_items = self._normalize_manual_items(manual_items)
            if normalized_manual_items is not None:
                needs_rebuild = any(
                    item["status"] == "missing" for item in normalized_manual_items
                )
            else:
                needs_rebuild = bool(old and old["needs_rebuild"])
                if sort_option == "manual" and (
                    old is None or old["criteria"] != criteria
                ):
                    needs_rebuild = True
            keys = list(folder_counts)
            values = [int(folder_counts[key]) for key in keys]
            if old:
                con.execute(
                    """
                    UPDATE media_filters
                    SET name = ?, criteria = ?::JSON,
                        folder_counts = map(?::VARCHAR[], ?::BIGINT[]),
                        total_count = ?, sort_order = ?, sort_option = ?,
                        needs_rebuild = ?, group_id = ?, is_system = ?,
                        is_visible = ?, last_modified = now()
                    WHERE filter_id = ?
                    """,
                    (
                        name,
                        self._serialize_criteria(criteria),
                        keys,
                        values,
                        total_count,
                        order,
                        sort_option,
                        needs_rebuild,
                        group_id,
                        is_system,
                        is_visible,
                        filter_id,
                    ),
                )
            else:
                con.execute(
                    """
                    INSERT INTO media_filters
                        (filter_id, name, criteria, folder_counts, total_count, sort_order,
                         sort_option, needs_rebuild, group_id, is_system, is_visible, last_modified)
                    VALUES (?, ?, ?::JSON, map(?::VARCHAR[], ?::BIGINT[]), ?, ?, ?, ?, ?, ?, ?, now())
                    """,
                    (
                        filter_id,
                        name,
                        self._serialize_criteria(criteria),
                        keys,
                        values,
                        total_count,
                        order,
                        sort_option,
                        needs_rebuild,
                        group_id,
                        is_system,
                        is_visible,
                    ),
                )
            if normalized_manual_items is not None:
                self._replace_manual_list(con, filter_id, normalized_manual_items)

        if retained_ids:
            con.execute(
                "DELETE FROM media_filters WHERE filter_id NOT IN (SELECT unnest(?::BIGINT[]))",
                (retained_ids,),
            )
        else:
            con.execute("DELETE FROM media_filters")
        con.execute(
            "DELETE FROM filter_manual_list "
            "WHERE filter_id NOT IN (SELECT filter_id FROM media_filters)"
        )

    def list_filters(self) -> list[SavedFilterRecord]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT mf.name, mf.criteria, mf.folder_counts, mf.total_count, "
                "mf.sort_option, mf.needs_rebuild, mf.group_id, mf.is_system, "
                "mf.is_visible, mf.last_modified, fg.name "
                "FROM media_filters mf "
                "LEFT JOIN filter_groups fg ON fg.group_id = mf.group_id "
                "ORDER BY mf.sort_order, lower(mf.name)"
            ).fetchall()
        return [
            {
                "name": name,
                "filters": json.loads(criteria),
                "folder_counts": dict(folder_counts or {}),
                "total_count": total_count,
                "sort_option": sort_option,
                "needs_rebuild": bool(needs_rebuild),
                "group_id": group_id,
                "group_name": group_name,
                "is_system": bool(is_system),
                "is_visible": bool(is_visible),
                "last_modified": last_modified,
            }
            for name, criteria, folder_counts, total_count, sort_option, needs_rebuild, group_id, is_system, is_visible, last_modified, group_name in rows
        ]

    def get_export_snapshot(
        self, cancel_requested: Callable[[], bool] | None = None
    ) -> FilterCatalogExportSnapshot:
        """Read all portable filter data from one consistent catalog snapshot."""

        def check_cancelled() -> None:
            if cancel_requested is not None and cancel_requested():
                raise FilterExportSnapshotCancelled

        check_cancelled()
        with self._connect() as con, transaction(con, db_name="filter export snapshot"):
            filter_rows = con.execute(
                "SELECT mf.name, mf.criteria, mf.sort_option, fg.name, "
                "mf.is_system, mf.is_visible "
                "FROM media_filters mf "
                "LEFT JOIN filter_groups fg ON fg.group_id = mf.group_id "
                "ORDER BY mf.sort_order, lower(mf.name)"
            ).fetchall()
            check_cancelled()
            group_rows = con.execute(
                "SELECT group_id, name, is_system FROM filter_groups "
                "ORDER BY is_system DESC, lower(name)"
            ).fetchall()
            check_cancelled()

            manual_items_by_filter: dict[str, list[tuple[str, str]]] = {}
            cursor = con.execute(
                "SELECT mf.name, m.media_folder, m.rel_path "
                "FROM filter_manual_list m "
                "JOIN media_filters mf ON mf.filter_id = m.filter_id "
                "WHERE mf.sort_option = 'manual' AND mf.is_system = FALSE "
                "ORDER BY mf.name, m.order_index"
            )
            while True:
                check_cancelled()
                rows = cursor.fetchmany(500)
                if not rows:
                    break
                for name, media_folder, rel_path in rows:
                    manual_items_by_filter.setdefault(name, []).append(
                        (media_folder, rel_path)
                    )
            check_cancelled()

        filters = tuple(
            FilterCatalogExportRecord(
                name=name,
                criteria_json=str(criteria),
                sort_option=sort_option,
                group_name=group_name,
                is_system=bool(is_system),
                is_visible=bool(is_visible),
                manual_items=tuple(manual_items_by_filter.get(name, ())),
            )
            for name, criteria, sort_option, group_name, is_system, is_visible in filter_rows
        )
        groups = tuple(
            (int(group_id), name, bool(is_system))
            for group_id, name, is_system in group_rows
        )
        return FilterCatalogExportSnapshot(filters=filters, groups=groups)

    def is_data_migration_complete(self, migration_key: str) -> bool:
        """Check whether a one-time catalog data migration has completed."""
        with self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM filter_data_migrations WHERE migration_key = ?",
                (migration_key,),
            ).fetchone()
        return row is not None

    def mark_data_migration_complete(self, migration_key: str) -> None:
        """Persist completion only after a catalog data migration succeeds."""
        if not migration_key.strip():
            raise ValueError("A data migration requires a non-empty key.")
        with self._connect() as con:
            con.execute(
                "INSERT INTO filter_data_migrations (migration_key) VALUES (?) "
                "ON CONFLICT (migration_key) DO NOTHING",
                (migration_key,),
            )

    def replace_all(self, records: list[SavedFilterRecord]) -> None:
        backup_database(str(self.db_path))
        with self._connect() as con, transaction(con):
            self._replace_all(con, records)

    def save_filter(
        self,
        name: str,
        criteria: Sequence[FilterCriterion],
        original_name: str | None = None,
        sort_option: str = "default",
        manual_items: list[dict[str, Any]] | None = None,
        group_id: int | None | _UnsetValue = GROUP_ID_UNSET,
        is_system: bool = False,
        is_visible: bool = True,
    ) -> None:
        backup_database(str(self.db_path))
        name, criteria, sort_option = self._normalize_record(
            {"name": name, "filters": criteria, "sort_option": sort_option}
        )

        serialized = self._serialize_criteria(criteria)

        with self._connect() as con, transaction(con):
            self._save_filter_inner(
                con,
                name,
                criteria,
                original_name,
                sort_option,
                manual_items,
                group_id,
                is_system,
                is_visible,
                serialized,
            )

    def _save_filter_inner(
        self,
        con: duckdb.DuckDBPyConnection,
        name: str,
        criteria: Sequence[FilterCriterion],
        original_name: str | None,
        sort_option: str,
        manual_items: list[dict[str, Any]] | None,
        group_id: int | None | _UnsetValue,
        is_system: bool,
        is_visible: bool,
        serialized: str,
    ) -> None:
        old_name = original_name or name
        old = con.execute(
            "SELECT filter_id, criteria, group_id, is_system, is_visible "
            "FROM media_filters WHERE lower(name) = lower(?)",
            (old_name,),
        ).fetchone()
        exact_match = con.execute(
            "SELECT 1 FROM media_filters WHERE name = ?",
            (name,),
        ).fetchone()
        if old is not None and exact_match is None and original_name is None:
            raise ValueError(
                f"A filter with the name '{name}' already exists. "
                "Filter names must be unique (case-insensitive)."
            )

        # Check for case-insensitive duplicate names
        existing_names = con.execute("SELECT name FROM media_filters").fetchall()
        existing_lower = {row[0].casefold() for row in existing_names}
        # Exclude the original name if this is a rename operation
        if original_name is not None:
            existing_lower.discard(original_name.casefold())
        # Exclude the current name if the filter already exists with this name
        # (e.g. during import, or when saving without a rename)
        if old is not None:
            existing_lower.discard(old_name.casefold())
        if name.casefold() in existing_lower:
            raise ValueError(
                f"A filter with the name '{name}' already exists. "
                "Filter names must be unique (case-insensitive)."
            )

        conflict = con.execute(
            "SELECT filter_id FROM media_filters WHERE name = ?",
            (name,),
        ).fetchone()
        if conflict and (old is None or conflict[0] != old[0]):
            con.execute("DELETE FROM media_filters WHERE name = ?", (name,))

        if old:
            old_filter_id = old[0]
            old_group_id = old[2] if len(old) > 2 else None
            stored_group_id = old_group_id if group_id is GROUP_ID_UNSET else group_id
            same_criteria = json.loads(old[1]) == criteria
            if same_criteria:
                con.execute(
                    "UPDATE media_filters SET name = ?, sort_option = ?, "
                    "group_id = ?, is_visible = ?, last_modified = now() "
                    "WHERE filter_id = ?",
                    (
                        name,
                        sort_option,
                        stored_group_id,
                        is_visible,
                        old_filter_id,
                    ),
                )
            else:
                con.execute(
                    """
                    UPDATE media_filters
                    SET name = ?, criteria = ?::JSON,
                        folder_counts = map(?::VARCHAR[], ?::BIGINT[]),
                        total_count = NULL, sort_option = ?,
                        needs_rebuild = ?,
                        group_id = ?, is_visible = ?,
                        last_modified = now()
                    WHERE filter_id = ?
                    """,
                    (
                        name,
                        serialized,
                        [],
                        [],
                        sort_option,
                        sort_option == "manual",
                        stored_group_id,
                        is_visible,
                        old_filter_id,
                    ),
                )
            # Always update manual_items when provided for manual sort filters,
            # even if criteria are unchanged (e.g. during import)
            if manual_items is not None and sort_option == "manual":
                normalized_items = self._replace_manual_list(
                    con, int(old_filter_id), manual_items
                )
                con.execute(
                    "UPDATE media_filters SET needs_rebuild = ? WHERE filter_id = ?",
                    (
                        any(item["status"] == "missing" for item in normalized_items),
                        old_filter_id,
                    ),
                )
        else:
            order_row = con.execute(
                "SELECT coalesce(max(sort_order), -1) + 1 FROM media_filters"
            ).fetchone()
            if order_row is None:
                raise RuntimeError("Unable to determine saved-filter ordering.")
            next_order = order_row[0]
            filter_id = SnowflakeIdGenerator().generate()
            stored_group_id = None if group_id is GROUP_ID_UNSET else group_id
            con.execute(
                """
                INSERT INTO media_filters
                    (filter_id, name, criteria, folder_counts, total_count,
                     sort_order, sort_option, needs_rebuild, group_id, is_system,
                     is_visible, last_modified)
                VALUES (?, ?, ?::JSON, map(?::VARCHAR[], ?::BIGINT[]), NULL,
                        ?, ?, ?, ?, ?, ?, now())
                """,
                (
                    filter_id,
                    name,
                    serialized,
                    [],
                    [],
                    next_order,
                    sort_option,
                    sort_option == "manual" and manual_items is None,
                    stored_group_id,
                    is_system,
                    is_visible,
                ),
            )
            if manual_items is not None and sort_option == "manual":
                normalized_items = self._replace_manual_list(
                    con, filter_id, manual_items
                )
                con.execute(
                    "UPDATE media_filters SET needs_rebuild = ? WHERE filter_id = ?",
                    (
                        any(item["status"] == "missing" for item in normalized_items),
                        filter_id,
                    ),
                )

    def delete_filter(self, name: str) -> None:
        backup_database(str(self.db_path))
        with self._connect() as con, transaction(con):
            filter_row = con.execute(
                "SELECT filter_id FROM media_filters WHERE name = ?", (name,)
            ).fetchone()
            if filter_row is not None:
                con.execute(
                    "DELETE FROM filter_manual_list WHERE filter_id = ?",
                    (filter_row[0],),
                )
            deleted = con.execute(
                "DELETE FROM media_filters WHERE name = ? RETURNING name",
                (name,),
            ).fetchone()
        if deleted is None:
            raise KeyError(f"Saved filter does not exist: {name}")

    def get_filter(self, name: str) -> SavedFilterRecord | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT mf.name, mf.criteria, mf.folder_counts, mf.total_count, "
                "mf.sort_option, mf.needs_rebuild, mf.group_id, mf.is_system, "
                "mf.is_visible, mf.last_modified, fg.name "
                "FROM media_filters mf "
                "LEFT JOIN filter_groups fg ON fg.group_id = mf.group_id "
                "WHERE mf.name = ?",
                (name,),
            ).fetchone()
        if row is None:
            return None
        return {
            "name": row[0],
            "filters": json.loads(row[1]),
            "folder_counts": dict(row[2] or {}),
            "total_count": row[3],
            "sort_option": row[4],
            "needs_rebuild": bool(row[5]),
            "group_id": row[6],
            "group_name": row[10],
            "is_system": bool(row[7]),
            "is_visible": bool(row[8]),
            "last_modified": row[9],
        }

    def get_manual_items(self, name: str) -> list[ManualFilterItem]:
        """Return a filter's persisted video rows in manual order."""
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT m.media_folder, m.media_id, m.rel_path, m.status
                FROM filter_manual_list AS m
                JOIN media_filters AS f ON f.filter_id = m.filter_id
                WHERE f.name = ?
                ORDER BY m.order_index
                """,
                (name,),
            ).fetchall()
        return [
            {
                "media_folder": media_folder,
                "media_id": int(media_id),
                "rel_path": rel_path,
                "status": status,
            }
            for media_folder, media_id, rel_path, status in rows
        ]

    def resolve_manual_items(
        self, items: list[ManualFilterItem]
    ) -> list[ManualFilterItem]:
        """Resolve media_id for imported manual items using media_folder and rel_path.

        Looks up each item's media_id from the corresponding media database.
        If a file is not found, media_id defaults to 0 and status is set to 'missing'.
        """
        if not items:
            return items

        # Group item indices by media_folder so batched lookups retain input order.
        items_by_folder: dict[str, list[tuple[int, ManualFilterItem]]] = {}
        resolved_items: list[ManualFilterItem | None] = [None] * len(items)
        for index, item in enumerate(items):
            folder = self.path_utils.normalize_path(str(item.get("media_folder", "")))
            if not folder:
                item["media_id"] = 0
                item["status"] = "missing"
                resolved_items[index] = item
                continue
            items_by_folder.setdefault(folder, []).append((index, item))

        for folder, indexed_items in items_by_folder.items():
            # Find the matching media config and database
            root = self.path_utils.path_identity(folder)
            configs = [
                config
                for config in (getattr(self.settings_state, "media_configs", []) or [])
                if self.path_utils.path_identity(
                    self.path_utils.normalize_path(str(config.get("path", "")))
                )
                == root
            ]
            if not configs:
                logger.warning(
                    "No configured media folder matches: %s — manual items will be marked missing",
                    folder,
                )
                for index, item in indexed_items:
                    item["media_id"] = 0
                    item["status"] = "missing"
                    resolved_items[index] = item
                continue

            db_path = self.settings_state.get_db_path(configs[0])
            normalized_db_path = self.path_utils.normalize_path(db_path)
            if not Path(normalized_db_path).is_file():
                logger.warning(
                    "Media database does not exist: %s — manual items will be marked missing",
                    normalized_db_path,
                )
                for index, item in indexed_items:
                    item["media_id"] = 0
                    item["status"] = "missing"
                    resolved_items[index] = item
                continue

            # Build full file paths and query the media database
            file_paths: list[str] = []
            for index, item in indexed_items:
                rel_path = self.path_utils.normalize_path(str(item.get("rel_path", "")))
                full_path = self.path_utils.normalize_path(
                    f"{folder}/{rel_path.lstrip('/')}"
                )
                file_paths.append(full_path)

            with duckdb.connect(normalized_db_path) as media_con:
                resolved_rows = media_con.execute(
                    f"""
                    SELECT id, file_path
                    FROM media_file
                    WHERE {self._path_list_match_sql("file_path")}
                    """,
                    (file_paths,),
                ).fetchall()

            resolved_map = {
                self.path_utils.path_identity(
                    self.path_utils.normalize_path(file_path)
                ): int(media_id)
                for media_id, file_path in resolved_rows
            }

            for index, item in indexed_items:
                rel_path = self.path_utils.normalize_path(str(item.get("rel_path", "")))
                full_path = self.path_utils.normalize_path(
                    f"{folder}/{rel_path.lstrip('/')}"
                )
                media_id = resolved_map.get(self.path_utils.path_identity(full_path))
                if media_id is not None:
                    item["media_id"] = media_id
                    item["status"] = "exists"
                else:
                    item["media_id"] = 0
                    item["status"] = "missing"
                resolved_items[index] = item

        return [item for item in resolved_items if item is not None]

    def mark_manual_items_stale(self, media_folder: str) -> list[str]:
        """Mark manual entries missing when a scan removed or replaced their media ID."""
        with self._lock:
            root_path = self.path_utils.normalize_path(media_folder)
            root = self.path_utils.path_identity(root_path)
            configs = [
                config
                for config in (getattr(self.settings_state, "media_configs", []) or [])
                if self.path_utils.path_identity(
                    self.path_utils.normalize_path(str(config.get("path", "")))
                )
                == root
            ]
            if not configs:
                raise ValueError(f"No configured media folder matches: {media_folder}")
            db_path = self.settings_state.get_db_path(configs[0])
            normalized_db_path = self.path_utils.normalize_path(db_path)
            if not Path(normalized_db_path).is_file():
                raise FileNotFoundError(
                    f"Media database does not exist: {normalized_db_path}"
                )

            with self._connect() as con:
                entries = con.execute(
                    f"""
                    SELECT m.filter_id, m.media_id, m.rel_path, m.status
                    FROM filter_manual_list AS m
                    WHERE {self._path_match_sql("m.media_folder")}
                    """,
                    (root,),
                ).fetchall()
            if not entries:
                return []

            expected_paths = [
                self.path_utils.normalize_path(f"{root_path}/{rel_path.lstrip('/')}")
                for _, _, rel_path, _ in entries
            ]
            with duckdb.connect(normalized_db_path) as media_con:
                resolved_rows = media_con.execute(
                    f"""
                    SELECT id, file_path
                    FROM media_file
                    WHERE {self._path_list_match_sql("file_path")}
                    """,
                    (expected_paths,),
                ).fetchall()
            resolved = {
                self.path_utils.path_identity(
                    self.path_utils.normalize_path(file_path)
                ): int(media_id)
                for media_id, file_path in resolved_rows
            }

            stale_rows = [
                (int(filter_id), int(media_id))
                for filter_id, media_id, rel_path, status in entries
                if status != "missing"
                and resolved.get(
                    self.path_utils.path_identity(
                        self.path_utils.normalize_path(
                            f"{root_path}/{str(rel_path).lstrip('/')}"
                        )
                    )
                )
                != int(media_id)
            ]
            if not stale_rows:
                return []
            stale_filter_ids = sorted({filter_id for filter_id, _ in stale_rows})

            with self._connect() as con, transaction(con):
                for filter_id, media_id in stale_rows:
                    con.execute(
                        f"""
                        UPDATE filter_manual_list
                        SET status = 'missing'
                        WHERE filter_id = ? AND media_id = ?
                          AND {self._path_match_sql("media_folder")}
                        """,
                        (filter_id, media_id, root),
                    )
                rows = con.execute(
                    "SELECT name FROM media_filters "
                    "WHERE filter_id IN (SELECT unnest(?::BIGINT[]))",
                    (stale_filter_ids,),
                ).fetchall()
                names = [str(row[0]) for row in rows]
                con.execute(
                    """
                    UPDATE media_filters
                    SET needs_rebuild = TRUE
                    WHERE filter_id IN (SELECT unnest(?::BIGINT[]))
                    """,
                    (stale_filter_ids,),
                )
            return names

    def get_display_count(
        self, name: str, selected_folders: list[str] | None = None
    ) -> int | None:
        record = self.get_filter(name)
        if record is None:
            return None
        total_count = record["total_count"]
        folder_counts = record["folder_counts"]
        if total_count is None:
            return None

        configured = {
            self.path_utils.path_identity(
                self.path_utils.normalize_path(str(config.get("path", "")))
            )
            for config in (getattr(self.settings_state, "media_configs", []) or [])
            if config.get("path")
        }
        selected = {
            self.path_utils.path_identity(self.path_utils.normalize_path(str(path)))
            for path in (selected_folders or [])
            if path
        }
        if not selected or configured.issubset(selected):
            return int(total_count)

        counts_by_path = {
            self.path_utils.path_identity(
                self.path_utils.normalize_path(str(path))
            ): int(count)
            for path, count in folder_counts.items()
        }
        return sum(counts_by_path.get(path, 0) for path in selected)

    def refresh_filter(self, name: str) -> dict[str, Any]:
        """Refresh cached counts and reconcile the expanded list for Manual filters."""
        with self._lock:
            # Read the filter definition and manual items in a single connection
            with self._connect() as con:
                row = con.execute(
                    "SELECT mf.filter_id, mf.name, mf.criteria, mf.folder_counts, "
                    "mf.total_count, mf.sort_option, mf.needs_rebuild, mf.group_id, "
                    "mf.is_system, mf.is_visible, mf.last_modified, fg.name "
                    "FROM media_filters mf "
                    "LEFT JOIN filter_groups fg ON fg.group_id = mf.group_id "
                    "WHERE mf.name = ?",
                    (name,),
                ).fetchone()
                if row is None:
                    raise KeyError(f"Saved filter does not exist: {name}")

                snapshot = {
                    "filter_id": int(row[0]),
                    "name": row[1],
                    "criteria": json.loads(row[2]),
                    "sort_option": row[5],
                    "needs_rebuild": bool(row[6]),
                    "group_id": row[7],
                    "group_name": row[11],
                    "is_system": bool(row[8]),
                    "is_visible": bool(row[9]),
                    "last_modified": row[10],
                }
                filter_id = snapshot["filter_id"]
                filters_criteria = snapshot["criteria"]
                sort_option = snapshot["sort_option"]

                # Read manual items inline if this is a manual-sorted filter
                existing_manual: list[dict[str, Any]] | None = None
                if sort_option == "manual":
                    mrows = con.execute(
                        """
                        SELECT media_folder, media_id, rel_path, status
                        FROM filter_manual_list
                        WHERE filter_id = ?
                        ORDER BY order_index
                        """,
                        (filter_id,),
                    ).fetchall()
                    existing_manual = [
                        {
                            "media_folder": mf,
                            "media_id": int(mid),
                            "rel_path": rp,
                            "status": st,
                        }
                        for mf, mid, rp, st in mrows
                    ]

        # Query media databases outside the lock (different DB files)
        self.db_filter.validate_media_databases(filters_criteria)
        counts = self.db_filter.count_filtered_media_folders(filters_criteria)
        manual_items: list[dict[str, Any]] | None = None
        if sort_option == "manual":
            matches = self.db_filter.matching_videos(filters_criteria)
            match_by_identity = {
                (
                    self.path_utils.path_identity(item["media_folder"]),
                    int(item["media_id"]),
                ): item
                for item in matches
            }
            manual_items = []
            seen: set[tuple[str, int]] = set()
            for item in existing_manual or []:
                identity = (
                    self.path_utils.path_identity(item["media_folder"]),
                    int(item["media_id"]),
                )
                match = match_by_identity.get(identity)
                if match is None or match["rel_path"] != item["rel_path"]:
                    continue
                manual_items.append(match)
                seen.add(identity)
            for match in matches:
                identity = (
                    self.path_utils.path_identity(match["media_folder"]),
                    int(match["media_id"]),
                )
                if identity not in seen:
                    manual_items.append(match)
                    seen.add(identity)

        # Write back updated counts in a single connection
        keys = list(counts)
        values = [counts[key] for key in keys]
        total = sum(values)
        with self._lock:
            with self._connect() as con:
                con.begin()
                try:
                    current = con.execute(
                        "SELECT name, criteria, sort_option, needs_rebuild, "
                        "last_modified FROM media_filters WHERE filter_id = ?",
                        (filter_id,),
                    ).fetchone()
                    if current is None:
                        raise RuntimeError(
                            f"Saved filter changed during refresh: {name}"
                        )
                    # Compare the write-time state against the read-time snapshot
                    # by name instead of positional indices, so column-order
                    # drift cannot silently disable the guard.
                    if (
                        current[0] != snapshot["name"]
                        or json.loads(current[1]) != filters_criteria
                        or current[2] != sort_option
                        or bool(current[3]) != snapshot["needs_rebuild"]
                        or current[4] != snapshot["last_modified"]
                    ):
                        raise RuntimeError(
                            f"Saved filter changed during refresh: {name}"
                        )

                    if manual_items is not None:
                        current_manual_rows = con.execute(
                            """
                            SELECT media_folder, media_id, rel_path, status
                            FROM filter_manual_list
                            WHERE filter_id = ?
                            ORDER BY order_index
                            """,
                            (filter_id,),
                        ).fetchall()
                        current_manual = [
                            {
                                "media_folder": media_folder,
                                "media_id": int(media_id),
                                "rel_path": rel_path,
                                "status": status,
                            }
                            for media_folder, media_id, rel_path, status in current_manual_rows
                        ]
                        if current_manual != existing_manual:
                            raise RuntimeError(
                                f"Saved filter changed during refresh: {name}"
                            )

                    con.execute(
                        """
                        UPDATE media_filters
                        SET folder_counts = map(?::VARCHAR[], ?::BIGINT[]),
                            total_count = ?,
                            needs_rebuild = CASE
                                WHEN sort_option = 'manual' THEN FALSE
                                ELSE needs_rebuild
                            END
                        WHERE filter_id = ?
                        """,
                        (keys, values, total, filter_id),
                    )
                    if manual_items is not None:
                        self._replace_manual_list(con, filter_id, manual_items)
                    con.commit()
                except Exception:
                    con.rollback()
                    raise

        logger.debug("Refreshed saved filter %s: %s media folders", name, total)

        # Build the return dict from data we already have (no extra connection)
        folder_counts = dict(counts)
        return {
            "name": name,
            "filters": filters_criteria,
            "folder_counts": folder_counts,
            "total_count": total,
            "sort_option": sort_option,
            "needs_rebuild": (
                False if sort_option == "manual" else snapshot["needs_rebuild"]
            ),
            "group_id": snapshot["group_id"],
            "group_name": snapshot["group_name"],
            "is_system": snapshot["is_system"],
            "is_visible": snapshot["is_visible"],
            "last_modified": snapshot["last_modified"],
        }

    # ---- Filter Group management ----

    def list_groups(self) -> list[dict[str, Any]]:
        """Return all filter groups with their filter counts."""
        with self._connect() as con:
            rows = con.execute(
                "SELECT fg.group_id, fg.name, fg.is_system, "
                "COUNT(mf.filter_id) AS filter_count "
                "FROM filter_groups fg "
                "LEFT JOIN media_filters mf ON mf.group_id = fg.group_id "
                "GROUP BY fg.group_id, fg.name, fg.is_system "
                "ORDER BY fg.is_system DESC, lower(fg.name)"
            ).fetchall()
        return [
            {
                "group_id": row[0],
                "name": row[1],
                "is_system": bool(row[2]),
                "filter_count": int(row[3]),
            }
            for row in rows
        ]

    def create_group(self, name: str) -> int:
        """Create a new user-defined filter group and return its group_id.

        Raises ValueError if a group with the same name already exists (case-insensitive).
        """
        name = name.strip()
        if not name:
            raise ValueError("Group name cannot be empty.")
        with self._connect() as con, transaction(con):
            # Check for case-insensitive duplicate
            existing = con.execute(
                "SELECT group_id FROM filter_groups WHERE lower(name) = lower(?)",
                (name,),
            ).fetchone()
            if existing is not None:
                raise ValueError(
                    f"A filter group with the name '{name}' already exists. "
                    "Group names must be unique (case-insensitive)."
                )
            group_id = SnowflakeIdGenerator().generate()
            con.execute(
                "INSERT INTO filter_groups (group_id, name, is_system) VALUES (?, ?, FALSE)",
                (group_id, name),
            )
            return int(group_id)

    def rename_group(self, group_id: int, new_name: str) -> None:
        """Rename a filter group.

        Raises ValueError if the group is system-defined or the name is taken.
        """
        new_name = new_name.strip()
        if not new_name:
            raise ValueError("Group name cannot be empty.")
        with self._connect() as con, transaction(con):
            group = con.execute(
                "SELECT name, is_system FROM filter_groups WHERE group_id = ?",
                (group_id,),
            ).fetchone()
            if group is None:
                raise KeyError(f"Filter group not found: {group_id}")
            if group[1]:
                raise ValueError("System filter groups cannot be renamed.")
            # Check for case-insensitive duplicate
            existing = con.execute(
                "SELECT group_id FROM filter_groups "
                "WHERE lower(name) = lower(?) AND group_id != ?",
                (new_name, group_id),
            ).fetchone()
            if existing is not None:
                raise ValueError(
                    f"A filter group with the name '{new_name}' already exists."
                )
            con.execute(
                "UPDATE filter_groups SET name = ? WHERE group_id = ?",
                (new_name, group_id),
            )

    def delete_group(self, group_id: int) -> None:
        """Delete a user-created filter group and ungroup its filters.

        Raises ValueError if the group is system-defined.
        """
        with self._connect() as con, transaction(con):
            group = con.execute(
                "SELECT is_system FROM filter_groups WHERE group_id = ?",
                (group_id,),
            ).fetchone()
            if group is None:
                raise KeyError(f"Filter group not found: {group_id}")
            if group[0]:
                raise ValueError("System filter groups cannot be deleted.")
            # Ungroup all filters in this group
            con.execute(
                "UPDATE media_filters SET group_id = NULL WHERE group_id = ?",
                (group_id,),
            )
            con.execute(
                "DELETE FROM filter_groups WHERE group_id = ?",
                (group_id,),
            )

    def set_filter_visibility(self, name: str, is_visible: bool) -> None:
        """Update the visibility flag for a saved filter."""
        with self._connect() as con:
            con.execute(
                "UPDATE media_filters SET is_visible = ?, last_modified = now() "
                "WHERE name = ?",
                (is_visible, name),
            )

    def set_filter_group(self, name: str, group_id: int | None) -> None:
        """Update the group assignment for a saved filter."""
        with self._connect() as con:
            con.execute(
                "UPDATE media_filters SET group_id = ?, last_modified = now() "
                "WHERE name = ?",
                (group_id, name),
            )
