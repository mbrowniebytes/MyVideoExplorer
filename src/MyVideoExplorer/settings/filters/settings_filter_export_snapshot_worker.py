from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.app.app_version import (
    __version__ as app_version,
)
from MyVideoExplorer.app.app_version import (
    format_version_for_display,
)
from MyVideoExplorer.db.filters.db_filters import (
    DbFilters,
    FilterCatalogExportSnapshot,
    FilterExportSnapshotCancelled,
)

logger = logging.getLogger(__name__)


class SettingsFilterExportSnapshotWorker(QThread):
    """Build a point-in-time filter export payload away from the GUI thread."""

    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, filter_store: DbFilters) -> None:
        super().__init__()
        self._filter_store = filter_store
        self.payload: dict[str, Any] | None = None

    def run(self) -> None:
        try:
            snapshot = self._filter_store.get_export_snapshot(
                self.isInterruptionRequested
            )
            if self.isInterruptionRequested():
                raise FilterExportSnapshotCancelled
            payload = build_filter_export_data(snapshot, self.isInterruptionRequested)
            if self.isInterruptionRequested():
                raise FilterExportSnapshotCancelled
        except FilterExportSnapshotCancelled:
            self.cancelled.emit()
        except Exception as error:
            logger.exception("Filter export snapshot failed")
            self.failed.emit(str(error))
        else:
            self.payload = payload
            self.completed.emit(payload)


def build_filter_export_data(
    snapshot: FilterCatalogExportSnapshot,
    cancel_requested: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    export_groups = []
    for group_id, name, is_system in snapshot.groups:
        _raise_if_cancelled(cancel_requested)
        if not is_system:
            export_groups.append({"group_id": group_id, "name": name})

    export_filters = []
    for filter_record in snapshot.filters:
        _raise_if_cancelled(cancel_requested)
        if filter_record.is_system:
            continue
        entry = {
            "name": filter_record.name,
            "filters": json.loads(filter_record.criteria_json),
            "sort_option": filter_record.sort_option,
            "group_name": filter_record.group_name or "",
            "is_visible": filter_record.is_visible,
        }
        if filter_record.sort_option == "manual":
            manual_items = []
            for index, (media_folder, rel_path) in enumerate(
                filter_record.manual_items, start=1
            ):
                if index % 500 == 1:
                    _raise_if_cancelled(cancel_requested)
                manual_items.append(
                    {
                        "order_index": index,
                        "media_folder": media_folder,
                        "rel_path": rel_path,
                    }
                )
            entry["manual_items"] = manual_items
        export_filters.append(entry)

    return {
        "app_version": format_version_for_display(app_version),
        "groups": export_groups,
        "filters": export_filters,
    }


def _raise_if_cancelled(cancel_requested: Callable[[], bool] | None) -> None:
    if cancel_requested is not None and cancel_requested():
        raise FilterExportSnapshotCancelled
