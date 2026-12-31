from __future__ import annotations

import msgspec

from MyVideoExplorer.settings.media.media_config_item import MediaConfigItem


class MediaExportPayload(msgspec.Struct):
    """Top-level payload for exported/imported media settings JSON files."""

    app_version: str
    media_configs: list[MediaConfigItem]
    db_enabled: bool
