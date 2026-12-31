from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CompareResult:
    """A single row in the comparison results."""

    local_title: str
    compare_title: str
    local_file_path: str
    compare_file_path: str
    match_score: int
    status: str
    confidence: float
    local_width: int | None
    local_height: int | None
    local_codec: str | None
    local_bitrate: int | None
    local_audio_channels: int | None
    local_audio_bitrate: int | None
    local_has_subtitles: bool
    local_file_size: int | None
    compare_width: int | None
    compare_height: int | None
    compare_codec: str | None
    compare_bitrate: int | None
    compare_audio_channels: int | None
    compare_audio_bitrate: int | None
    compare_has_subtitles: bool
    compare_file_size: int | None
