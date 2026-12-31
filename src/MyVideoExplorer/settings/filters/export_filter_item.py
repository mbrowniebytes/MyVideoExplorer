from __future__ import annotations

from typing import Any

import msgspec

from MyVideoExplorer.settings.filters.export_manual_item import ExportManualItem


class ExportFilterItem(msgspec.Struct):
    """A filter entry in an exported filter JSON payload."""

    name: str
    filters: list[dict[str, Any]]
    sort_option: str
    group_name: str = ""
    is_visible: bool = True
    manual_items: list[ExportManualItem] | None = None
