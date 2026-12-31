from __future__ import annotations

from typing import Any, Protocol


class MediaNavSearchSettingsProtocol(Protocol):
    media_configs: list[dict[str, Any]]

    def db_enabled(self) -> bool: ...

    def get_db_path(self, config: dict[str, Any], /) -> str: ...
