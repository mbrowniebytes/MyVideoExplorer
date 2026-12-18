from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

QualityDirection = Literal["local", "compare", "equal"]

DEFAULT_QUALITY_WEIGHTS = {
    "bitrate": 25,
    "resolution": 25,
    "codec": 20,
    "audio_channels": 15,
    "file_size": 10,
    "subtitles": 5,
}
QUALITY_CRITERION_PRIORITY = (
    "bitrate",
    "resolution",
    "codec",
    "audio_channels",
    "file_size",
    "subtitles",
)
MAX_QUALITY_WEIGHT = 100

# Container fallbacks keyed by file suffix, used only when stream codec metadata is absent.
CONTAINER_ALIASES: dict[str, str] = {".mkv": "mkv", ".mp4": "mp4", ".avi": "avi"}
# Ranking of normalized codecs/containers; higher is better.
CODEC_RANKS: dict[str, int] = {
    "avi": 1,
    "mp4": 2,
    "mkv": 3,
    "h265": 4,
    "h264": 5,
    "av1": 6,
    "av2": 7,
}


@dataclass(frozen=True)
class QualityComparison:
    """Typed quality comparison shared by the service and table model."""

    direction: QualityDirection
    local_points: int
    compare_points: int

    @property
    def points_difference(self) -> int:
        """Return a nonzero effective difference for a tie-broken winner."""
        return max(
            abs(self.local_points - self.compare_points),
            int(self.direction != "equal"),
        )


def compare_quality(
    local_width: int | None,
    local_height: int | None,
    local_codec: str | None,
    local_bitrate: int | None,
    local_audio_channels: int | None,
    local_has_subtitles: bool | None,
    local_file_size: int | None,
    compare_width: int | None,
    compare_height: int | None,
    compare_codec: str | None,
    compare_bitrate: int | None,
    compare_audio_channels: int | None,
    compare_has_subtitles: bool | None,
    compare_file_size: int | None,
    weights: Mapping[str, int] | None = None,
    local_path: str | Path | None = None,
    compare_path: str | Path | None = None,
) -> QualityComparison:
    """Compare media quality using the weighted rules shown by the UI."""
    active_weights = validate_quality_weights(weights)
    advantages = {
        "resolution": _compare_resolution(
            local_width, local_height, compare_width, compare_height
        ),
        "bitrate": _compare_positive_values(local_bitrate, compare_bitrate),
        "codec": _compare_codecs(local_codec, local_path, compare_codec, compare_path),
        "audio_channels": _compare_positive_values(
            local_audio_channels, compare_audio_channels
        ),
        "file_size": _compare_positive_values(local_file_size, compare_file_size),
        "subtitles": _compare_subtitles(local_has_subtitles, compare_has_subtitles),
    }
    local_points = 0
    compare_points = 0
    for criterion, advantage in advantages.items():
        weight = active_weights[criterion]
        if advantage > 0:
            local_points += weight
        elif advantage < 0:
            compare_points += weight

    if local_points > compare_points:
        direction: QualityDirection = "local"
    elif compare_points > local_points:
        direction = "compare"
    else:
        direction = "equal"
        for criterion in QUALITY_CRITERION_PRIORITY:
            if active_weights[criterion] and advantages[criterion]:
                direction = "local" if advantages[criterion] > 0 else "compare"
                break

    return QualityComparison(direction, local_points, compare_points)


def validate_quality_weights(weights: Mapping[str, int] | None) -> dict[str, int]:
    """Return complete bounded weights, replacing invalid entries with defaults."""
    if weights is None:
        return dict(DEFAULT_QUALITY_WEIGHTS)
    validated: dict[str, int] = {}
    for key, default in DEFAULT_QUALITY_WEIGHTS.items():
        value = weights.get(key, default)
        validated[key] = (
            value
            if isinstance(value, int)
            and not isinstance(value, bool)
            and 0 <= value <= MAX_QUALITY_WEIGHT
            else default
        )
    return validated


def _compare_positive_values(local: int | None, compare: int | None) -> int:
    if local is None or compare is None or local <= 0 or compare <= 0:
        return 0
    return _compare_values(local, compare)


def _compare_resolution(
    local_width: int | None,
    local_height: int | None,
    compare_width: int | None,
    compare_height: int | None,
) -> int:
    if (
        local_width is None
        or local_height is None
        or compare_width is None
        or compare_height is None
        or min(local_width, local_height, compare_width, compare_height) <= 0
    ):
        return 0
    return _compare_values(local_width * local_height, compare_width * compare_height)


def _compare_values(local: int, compare: int) -> int:
    return (local > compare) - (local < compare)


def _compare_subtitles(local: bool | None, compare: bool | None) -> int:
    if local is None or compare is None:
        return 0
    return _compare_values(int(local), int(compare))


def _compare_codecs(
    local_codec: str | None,
    local_path: str | Path | None,
    compare_codec: str | None,
    compare_path: str | Path | None,
) -> int:
    local_rank = codec_rank(local_codec, local_path)
    compare_rank = codec_rank(compare_codec, compare_path)
    if not local_rank or not compare_rank:
        return 0
    return _compare_values(local_rank, compare_rank)


def normalize_codec(
    codec: str | None, file_path: str | Path | None = None
) -> str | None:
    """Normalize known stream codec aliases; use containers only as a fallback."""
    if codec is None or not codec.strip():
        suffix = Path(file_path).suffix.casefold() if file_path else ""
        return CONTAINER_ALIASES.get(suffix)

    normalized = re.sub(r"[^a-z0-9]+", "", codec.casefold())
    if "av02" in normalized or "av2" in normalized:
        return "av2"
    if "av01" in normalized or "av1" in normalized:
        return "av1"
    if any(alias in normalized for alias in ("h264", "avc", "x264")):
        return "h264"
    if any(alias in normalized for alias in ("h265", "hevc", "hev1", "hvc1", "x265")):
        return "h265"
    return None


def codec_rank(codec: str | None, file_path: str | Path | None = None) -> int:
    """Return the ranking of a known video codec or container fallback.

    Order (higher is better): AV2 > AV1 > H.264 > H.265 > MKV > MP4 > AVI.
    Unlisted stream codecs are not ranked (0).
    """
    return CODEC_RANKS.get(normalize_codec(codec, file_path) or "", 0)
