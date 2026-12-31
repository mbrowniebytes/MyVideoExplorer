from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from MyVideoExplorer.db.models.play_history import PlayHistory
from MyVideoExplorer.media_info_side.media_info_side_operation import (
    MediaInfoSideOperation,
)


@dataclass(frozen=True)
class MediaInfoSideRequest:
    operation: MediaInfoSideOperation
    generation: int
    file_path: str
    qty_played: int | None = None
    last_played: date | None = None
    tags: tuple[str, ...] | None = None
    previous_history: PlayHistory | None = None
    previous_tags: tuple[str, ...] | None = None
    assignment_tag: str | None = None
