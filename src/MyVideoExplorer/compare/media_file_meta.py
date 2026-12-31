from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MediaFileMeta:
    """Metadata for a single media file from DuckDB."""

    file_path: str
    title: str
    year: int | None
    file_size: int | None
    width: int | None
    height: int | None
    codec: str | None
    bitrate: int | None
    audio_channels: int | None
    audio_bitrate: int | None
    has_subtitles: bool
