from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.db.db_filters import DbFilters
from MyVideoExplorer.db.models.saved_filter import SavedFilterRecord
from MyVideoExplorer.settings.export_schemas import FilterExportPayload

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FilterImportResult:
    imported_filters: int
    failures: tuple[str, ...]
    saved_filters: tuple[SavedFilterRecord, ...]
    cancelled: bool


class SettingsFilterImportWorker(QThread):
    """Persist imported filter data without mutating GUI-owned settings state."""

    progress = Signal(int, int, str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, filter_store: DbFilters, payload: FilterExportPayload) -> None:
        super().__init__()
        self._filter_store = filter_store
        self._payload = payload
        self.result: FilterImportResult | None = None

    def run(self) -> None:
        try:
            result = self._import_filters()
        except Exception as error:
            logger.exception("Filter import persistence failed")
            self.failed.emit(str(error))
        else:
            self.result = result
            self.completed.emit(result)

    def _import_filters(self) -> FilterImportResult:
        existing_groups = self._filter_store.list_groups()
        group_map: dict[str, int] = {
            group["name"].casefold(): group["group_id"] for group in existing_groups
        }
        failures: list[str] = []
        imported = 0
        current = 0
        total = len(self._payload.groups) + len(self._payload.filters)
        cancelled = False

        for group in self._payload.groups:
            if self.isInterruptionRequested():
                cancelled = True
                break
            name = group.name.strip()
            if name and name.casefold() not in group_map:
                try:
                    group_map[name.casefold()] = self._filter_store.create_group(name)
                except Exception as error:
                    logger.exception("Failed to import filter group '%s'", name)
                    failures.append(f"Group '{name}': {error}")
            current += 1
            self.progress.emit(current, total, name)

        if not cancelled:
            for item in self._payload.filters:
                if self.isInterruptionRequested():
                    cancelled = True
                    break
                name = item.name.strip()
                if not name:
                    failures.append("Unnamed filter: filter name is empty.")
                    current += 1
                    self.progress.emit(current, total, name)
                    continue

                try:
                    group_id = None
                    if item.group_name:
                        group_id = group_map.get(item.group_name.casefold())
                        if group_id is None:
                            raise ValueError(
                                f"Filter group '{item.group_name}' is unavailable"
                            )

                    manual_items: list[dict[str, Any]] | None = None
                    if item.manual_items is not None:
                        manual_items = [
                            {
                                "order_index": manual_item.order_index,
                                "media_folder": manual_item.media_folder,
                                "rel_path": manual_item.rel_path,
                            }
                            for manual_item in sorted(
                                item.manual_items,
                                key=lambda candidate: candidate.order_index,
                            )
                        ]
                        manual_items = self._filter_store.resolve_manual_items(
                            manual_items
                        )
                    self._filter_store.save_filter(
                        name=name,
                        criteria=item.filters,
                        sort_option=item.sort_option,
                        manual_items=manual_items,
                        group_id=group_id,
                        is_visible=item.is_visible,
                    )
                    imported += 1
                except Exception as error:
                    logger.exception("Failed to import filter '%s'", name)
                    failures.append(f"{name}: {error}")
                current += 1
                self.progress.emit(current, total, name)

        cancelled = cancelled or self.isInterruptionRequested()
        saved_filters = tuple(self._filter_store.list_filters())
        return FilterImportResult(
            imported_filters=imported,
            failures=tuple(failures),
            saved_filters=saved_filters,
            cancelled=cancelled,
        )
