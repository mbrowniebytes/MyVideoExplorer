from __future__ import annotations

from typing import Protocol


class SearchTagStoreProtocol(Protocol):
    def list_tags(self) -> list[dict[str, str]]: ...

    def get_tag_counts(self) -> dict[str, int]: ...
