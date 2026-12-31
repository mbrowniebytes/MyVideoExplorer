from __future__ import annotations

import msgspec


class ExportGroup(msgspec.Struct):
    """A filter group entry in an exported filter JSON payload."""

    group_id: int
    name: str
