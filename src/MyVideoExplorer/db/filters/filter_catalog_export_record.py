from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FilterCatalogExportRecord:
    name: str
    criteria_json: str
    sort_option: str
    group_name: str | None
    is_system: bool
    is_visible: bool
    manual_items: tuple[tuple[str, str], ...]
