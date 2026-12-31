from __future__ import annotations

from typing import Any, Protocol


class TagStateProtocol(Protocol):
    tags: list[dict[str, str]]
    tags_changed: Any
    tag_counts_changed: Any

    def add_tag(self, tag: str) -> Any: ...

    def set_tags(self, tags: list[dict[str, str]]) -> Any: ...
