from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class RecursiveDiscoveryResult:
    """Outcome of recursive video discovery, including partial traversal results."""

    status: Literal["complete", "partial", "error", "cancelled"]
    videos: tuple[str, ...] = ()
    error: str | None = None
