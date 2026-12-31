from __future__ import annotations

import msgspec


class TagItem(msgspec.Struct):
    """A tag entry in an exported tags JSON payload."""

    tag: str
    color: str = "#808080"
