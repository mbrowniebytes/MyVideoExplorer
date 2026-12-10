from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    MediaNavSearchCriteria,
)
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModelType

SearchItemSnapshot = tuple[
    FileUtilModelType, str, str, int, str | None, str | None, int | None
]
PlaylistPlayerConfig = tuple[str, str, str] | None


@dataclass(frozen=True)
class SearchOperationResult:
    """Immutable result emitted by a media search worker."""

    criteria: MediaNavSearchCriteria
    items: tuple[SearchItemSnapshot, ...]


@dataclass(frozen=True)
class PlaylistOperationResult:
    """Immutable result emitted by a filtered-playlist worker."""

    paths: tuple[str, ...]
    player_config: PlaylistPlayerConfig
