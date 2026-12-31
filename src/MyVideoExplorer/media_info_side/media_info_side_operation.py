from __future__ import annotations

from enum import Enum


class MediaInfoSideOperation(Enum):
    LOAD = "load"
    SAVE_PLAY_COUNT = "save_play_count"
    SAVE_LAST_PLAYED = "save_last_played"
    SAVE_TAGS = "save_tags"
