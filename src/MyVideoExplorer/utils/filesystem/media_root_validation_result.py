from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.utils.filesystem.media_root_validation_issue import (
    MediaRootValidationIssue,
)


@dataclass(frozen=True)
class MediaRootValidationResult:
    valid_roots: tuple[str, ...]
    invalid_roots: tuple[str, ...]
    issues: tuple[MediaRootValidationIssue, ...]
