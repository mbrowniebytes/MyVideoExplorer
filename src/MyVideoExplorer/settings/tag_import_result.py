from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TagImportResult:
    failed_tags: tuple[str, ...]
    tags: tuple[tuple[str, str], ...] | None
    error: str | None = None
