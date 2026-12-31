from __future__ import annotations

from typing import Any, Protocol


class FileUtilLoggerProtocol(Protocol):
    def debug(
        self, message: str, *, extra_info: dict[str, Any] | None = None
    ) -> None: ...

    def error(
        self, message: str, *, extra_info: dict[str, Any] | None = None
    ) -> None: ...
