from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MediaRootValidationIssue:
    path: str
    message: str
