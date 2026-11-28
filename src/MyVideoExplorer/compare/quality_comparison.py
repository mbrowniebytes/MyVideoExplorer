from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

QualityDirection = Literal["local", "compare", "equal"]


@dataclass(frozen=True)
class QualityComparison:
    """Typed quality comparison shared by the service and table model."""

    direction: QualityDirection
    local_points: int
    compare_points: int

    @property
    def points_difference(self) -> int:
        """Return the absolute difference between the two quality scores."""
        return abs(self.local_points - self.compare_points)


def compare_quality(
    local_width: int | None,
    local_height: int | None,
    local_codec: str | None,
    local_bitrate: int | None,
    local_audio_channels: int | None,
    local_audio_bitrate: int | None,
    local_has_subtitles: bool,
    local_file_size: int | None,
    compare_width: int | None,
    compare_height: int | None,
    compare_codec: str | None,
    compare_bitrate: int | None,
    compare_audio_channels: int | None,
    compare_audio_bitrate: int | None,
    compare_has_subtitles: bool,
    compare_file_size: int | None,
) -> QualityComparison:
    """Compare media quality using the weighted rules shown by the UI."""
    local_points = 0
    compare_points = 0

    local_resolution = (local_width or 0) * (local_height or 0)
    compare_resolution = (compare_width or 0) * (compare_height or 0)
    if local_resolution > compare_resolution:
        local_points += 2
    elif compare_resolution > local_resolution:
        compare_points += 2

    if local_file_size and compare_file_size:
        ratio = local_file_size / compare_file_size
        if ratio > 1.25:
            local_points += 1
        elif ratio < 0.75:
            compare_points += 1

    local_codec_rank = codec_rank(local_codec)
    compare_codec_rank = codec_rank(compare_codec)
    if local_codec_rank > compare_codec_rank:
        local_points += 1
    elif compare_codec_rank > local_codec_rank:
        compare_points += 1

    if local_bitrate and compare_bitrate:
        ratio = local_bitrate / compare_bitrate
        if ratio > 1.25:
            local_points += 1
        elif ratio < 0.75:
            compare_points += 1

    if (local_audio_channels or 0) > (compare_audio_channels or 0):
        local_points += 1
    elif (compare_audio_channels or 0) > (local_audio_channels or 0):
        compare_points += 1

    if (local_audio_bitrate or 0) > (compare_audio_bitrate or 0):
        local_points += 1
    elif (compare_audio_bitrate or 0) > (local_audio_bitrate or 0):
        compare_points += 1

    if local_has_subtitles and not compare_has_subtitles:
        local_points += 1
    elif compare_has_subtitles and not local_has_subtitles:
        compare_points += 1

    if local_points > compare_points:
        direction: QualityDirection = "local"
    elif compare_points > local_points:
        direction = "compare"
    else:
        direction = "equal"

    return QualityComparison(direction, local_points, compare_points)


def codec_rank(codec: str | None) -> int:
    """Return the ranking of a video codec (higher is better)."""
    if not codec:
        return 0
    codec_lower = codec.lower()
    ranks = {
        "av2": 8,
        "av1": 7,
        "h265": 5,
        "hevc": 5,
        "h264": 4,
        "avc": 4,
        "mkv": 3,
        "mp4": 2,
        "avi": 1,
    }
    for key, rank in ranks.items():
        if key in codec_lower:
            return rank
    return 0
