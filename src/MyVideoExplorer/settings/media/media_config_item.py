from __future__ import annotations

import msgspec


class MediaConfigItem(msgspec.Struct):
    """A media folder config entry in an exported media JSON payload."""

    label: str
    path: str
    icon: str = "fa6s.folder"
    media_type: str = "movie"
