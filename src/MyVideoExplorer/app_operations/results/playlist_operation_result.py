from __future__ import annotations

from dataclasses import dataclass

PlaylistPlayerConfig = tuple[str, str, str] | None


@dataclass(frozen=True)
class PlaylistOperationResult:
    """Immutable result emitted by a filtered-playlist worker."""

    paths: tuple[str, ...]
    player_config: PlaylistPlayerConfig
