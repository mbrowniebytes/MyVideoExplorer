from __future__ import annotations

from typing import Protocol


class InterruptibleConnection(Protocol):
    def interrupt(self) -> None: ...
