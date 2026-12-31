from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.db.filters.saved_filter import SavedFilterRecord


@dataclass(frozen=True)
class FilterImportResult:
    imported_filters: int
    failures: tuple[str, ...]
    saved_filters: tuple[SavedFilterRecord, ...]
    cancelled: bool
