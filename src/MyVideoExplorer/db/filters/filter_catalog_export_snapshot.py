from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.db.filters.filter_catalog_export_record import (
    FilterCatalogExportRecord,
)


@dataclass(frozen=True)
class FilterCatalogExportSnapshot:
    filters: tuple[FilterCatalogExportRecord, ...]
    groups: tuple[tuple[int, str, bool], ...]
