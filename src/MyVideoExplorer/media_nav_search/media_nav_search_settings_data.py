from __future__ import annotations

from typing import Protocol


class SearchSettingsDataProtocol(Protocol):
    tags: list[dict[str, str]]
