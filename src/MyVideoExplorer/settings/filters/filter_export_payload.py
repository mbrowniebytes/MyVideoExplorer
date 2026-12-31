from __future__ import annotations

import msgspec

from MyVideoExplorer.settings.filters.export_filter_item import ExportFilterItem
from MyVideoExplorer.settings.filters.export_group import ExportGroup


class FilterExportPayload(msgspec.Struct):
    """Top-level payload for exported/imported filter JSON files."""

    app_version: str
    groups: list[ExportGroup]
    filters: list[ExportFilterItem]
