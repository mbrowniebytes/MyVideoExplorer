from __future__ import annotations

from typing import Protocol


class TagCloudProtocol(Protocol):
    def get_tags(self) -> list[str]: ...

    def add_tag(self, tag: str, emit_signal: bool = True) -> None: ...
