from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import duckdb

from MyVideoExplorer.db.db_backup import backup_database
from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.db.filters.filter_catalog_export_record import (
    FilterCatalogExportRecord,
)
from MyVideoExplorer.db.filters.filter_catalog_export_snapshot import (
    FilterCatalogExportSnapshot,
)
from MyVideoExplorer.db.filters.filter_catalog_export_snapshot_reader import (
    FilterCatalogExportSnapshotReader,
)
from MyVideoExplorer.db.filters.filter_export_snapshot_cancelled import (
    FilterExportSnapshotCancelled,
)
from MyVideoExplorer.db.filters.filter_group_id_unset import GROUP_ID_UNSET, _UnsetValue
from MyVideoExplorer.db.filters.filter_group_store import FilterGroupStore
from MyVideoExplorer.db.filters.filter_manual_order_store import FilterManualOrderStore
from MyVideoExplorer.db.filters.filter_refresh_service import FilterRefreshService
from MyVideoExplorer.db.filters.saved_filter import (
    ManualFilterItem,
    SavedFilterRecord,
)
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion
from MyVideoExplorer.utils.text.name_validation import validate_name

DEFAULT_FILTER_DB_PATH = Path("db") / "filter_catalog.db"
FILTER_SORT_OPTIONS = {
    "default",
    "manual",
    "a_z",
    "z_a",
    "last_played",
    "qty_played",
}

__all__ = [
    "DEFAULT_FILTER_DB_PATH",
    "FILTER_SORT_OPTIONS",
    "GROUP_ID_UNSET",
    "DbFilters",
    "FilterCatalogExportRecord",
    "FilterCatalogExportSnapshot",
    "FilterExportSnapshotCancelled",
]


class DbFilters:
    """Persist saved filters, cached counts, and optional manual video ordering."""

    def __init__(
        self,
        settings_state: Any,
        db_path: Path | str = DEFAULT_FILTER_DB_PATH,
        path_utils: FileUtils | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        self.settings_state = settings_state
        self.db_path = Path(db_path)
        self.path_utils = path_utils or FileUtils()
        self.db_service = db_service or MediaDatabaseService(self.path_utils)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_filter = DbFilter(settings_state, self.path_utils, self.db_service)
        self._lock = threading.Lock()
        self._initialize()
        self._manual_order = FilterManualOrderStore(
            self.settings_state,
            self.db_path,
            self.path_utils,
            self._lock,
            self.db_service,
        )
        self._group_store = FilterGroupStore(self.db_path, self.path_utils)
        self._export_snapshot_reader = FilterCatalogExportSnapshotReader(
            self.db_path, self.path_utils
        )
        self._refresh_service = FilterRefreshService(
            self.db_path,
            self.path_utils,
            self.db_filter,
            self._manual_order,
            self._lock,
        )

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
                normalized_manual_items = self._manual_order.normalize_items(
                    manual_items
                )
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
                self._manual_order.replace_manual_list(
                    con, filter_id, normalized_manual_items
                )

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
        return self._export_snapshot_reader.get_export_snapshot(cancel_requested)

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
                normalized_items = self._manual_order.replace_manual_list(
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
                normalized_items = self._manual_order.replace_manual_list(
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
        return self._manual_order.get_manual_items(name)

    def resolve_manual_items(
        self, items: list[ManualFilterItem]
    ) -> list[ManualFilterItem]:
        """Resolve media_id for imported manual items using media_folder and rel_path.

        Looks up each item's media_id from the corresponding media database.
        If a file is not found, media_id defaults to 0 and status is set to 'missing'.
        """
        return self._manual_order.resolve_manual_items(items)

    def mark_manual_items_stale(self, media_folder: str) -> list[str]:
        """Mark manual entries missing when a scan removed or replaced their media ID."""
        return self._manual_order.mark_manual_items_stale(media_folder)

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

    def refresh_filter(
        self,
        name: str,
        cancellation: QueryCancellation | None = None,
    ) -> dict[str, Any]:
        """Refresh cached counts and reconcile the expanded list for Manual filters."""
        return self._refresh_service.refresh_filter(name, cancellation=cancellation)

    # ---- Filter Group management ----

    def list_groups(self) -> list[dict[str, Any]]:
        """Return all filter groups with their filter counts."""
        return self._group_store.list_groups()

    def create_group(self, name: str) -> int:
        """Create a new user-defined filter group and return its group_id.

        Raises ValueError if a group with the same name already exists (case-insensitive).
        """
        return self._group_store.create_group(name)

    def mark_group_as_system(self, group_id: int) -> None:
        """Mark an existing filter group as system-owned."""
        self._group_store.mark_group_as_system(group_id)

    def rename_group(self, group_id: int, new_name: str) -> None:
        """Rename a filter group.

        Raises ValueError if the group is system-defined or the name is taken.
        """
        self._group_store.rename_group(group_id, new_name)

    def delete_group(self, group_id: int) -> None:
        """Delete a user-created filter group and ungroup its filters.

        Raises ValueError if the group is system-defined.
        """
        self._group_store.delete_group(group_id)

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
        self._group_store.set_filter_group(name, group_id)
