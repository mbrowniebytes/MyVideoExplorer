from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _TagCountsResult:
    generation: int
    counts: dict[str, int] | None = None
    error: str | None = None
