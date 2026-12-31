from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import duckdb

from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.db.filters.filter_catalog_export_record import (
    FilterCatalogExportRecord,
)
from MyVideoExplorer.db.filters.filter_catalog_export_snapshot import (
    FilterCatalogExportSnapshot,
)
from MyVideoExplorer.db.filters.filter_export_snapshot_cancelled import (
    FilterExportSnapshotCancelled,
)
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class FilterCatalogExportSnapshotReader:
    """Collect a consistent, portable snapshot of filter catalog data."""

    def __init__(self, db_path: Path, path_utils: FileUtils) -> None:
        self.db_path = db_path
        self.path_utils = path_utils

    def get_export_snapshot(
        self, cancel_requested: Callable[[], bool] | None = None
    ) -> FilterCatalogExportSnapshot:
        """Read all portable filter data from one consistent catalog snapshot."""

        def check_cancelled() -> None:
            if cancel_requested is not None and cancel_requested():
                raise FilterExportSnapshotCancelled

        check_cancelled()
        db_path = self.path_utils.normalize_path(self.db_path)
        with (
            duckdb.connect(db_path) as con,
            transaction(con, db_name="filter export snapshot"),
        ):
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
