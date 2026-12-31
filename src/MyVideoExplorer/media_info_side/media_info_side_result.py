from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.db.models.play_history import PlayHistory
from MyVideoExplorer.media_info_side.media_info_side_request import (
    MediaInfoSideRequest,
)


@dataclass(frozen=True)
class MediaInfoSideResult:
    request: MediaInfoSideRequest
    history: PlayHistory | None = None
    tags: tuple[str, ...] | None = None
    history_error: str | None = None
    tags_error: str | None = None
    saved: bool | None = None
    error: str | None = None
