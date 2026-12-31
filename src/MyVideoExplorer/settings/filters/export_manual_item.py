from __future__ import annotations

import msgspec


class ExportManualItem(msgspec.Struct):
    """A single manual sort item within a filter.

    Only portable fields are exported: media_folder and rel_path.
    The media_id is resolved from the target database on import.
    """

    order_index: int
    media_folder: str
    rel_path: str
