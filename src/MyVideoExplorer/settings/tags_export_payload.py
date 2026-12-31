from __future__ import annotations

import msgspec

from MyVideoExplorer.settings.tag_item import TagItem


class TagsExportPayload(msgspec.Struct):
    """Top-level payload for exported/imported tags JSON files."""

    app_version: str
    tags: list[TagItem]
