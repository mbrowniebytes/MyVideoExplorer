from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt

from MyVideoExplorer.compare.compare_result_schema import COMPARE_RESULT_COLUMN_INDEX
from MyVideoExplorer.compare.quality_comparison import compare_quality

COMPARE_COLUMNS: list[dict[str, Any]] = [
    {"key": "row_number", "title": "#", "width": 40},
    {"key": "title", "title": "Title (Local/Compare)", "width": 250},
    {
        "key": "file_size",
        "title": "Size",
        "width": 100,
        "align": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
    },
    {
        "key": "status",
        "title": "Status",
        "width": 80,
        "align": Qt.AlignmentFlag.AlignCenter,
    },
    {
        "key": "match_score",
        "title": "Score",
        "width": 80,
        "align": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
    },
    {
        "key": "resolution",
        "title": "Resolution",
        "width": 100,
        "align": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
    },
    {
        "key": "codec",
        "title": "Codec",
        "width": 100,
        "align": Qt.AlignmentFlag.AlignCenter,
    },
    {
        "key": "bitrate",
        "title": "Bitrate",
        "width": 100,
        "align": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
    },
    {
        "key": "audio",
        "title": "Audio",
        "width": 120,
        "align": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
    },
    {
        "key": "has_subtitles",
        "title": "Subs",
        "width": 60,
        "align": Qt.AlignmentFlag.AlignCenter,
    },
    {"key": "file_extension", "title": "Extension", "width": 80},
]


def format_resolution(width: int | None, height: int | None) -> str:
    if width and height:
        return f"{width}x{height}"
    return ""


def format_bitrate(bitrate: int | None) -> str:
    if bitrate:
        return f"{bitrate / 1_000_000:.1f} Mbps"
    return ""


def format_file_size(size: int | None) -> str:
    if size is None:
        return ""
    return f"{size / 1_073_741_824:.2f} GB"


def format_file_extension(file_path: str | None) -> str:
    if not file_path:
        return ""
    return Path(file_path).suffix


def format_score(
    match_score: float | None,
    confidence: float | None,
    quality_side: str = "equal",
    points_diff: int = 0,
    status: str = "match",
) -> str:
    """Format score adjusted by quality difference for 'similar' entries.

    For 'similar' status, the better side gets a higher score and the worse
    side gets a lower score, scaled by the match confidence. Used by both
    the compare grid model and the CSV report so they show the same score.
    """
    score = int(match_score if match_score is not None else 0)
    if status == "similar" and points_diff > 0:
        ratio = (
            confidence
            if confidence is not None and 0 < confidence <= 1
            else score / 100
        )
        adjustment = max(1, round(points_diff * ratio))
        if quality_side == "local":
            score = score + adjustment
        elif quality_side == "compare":
            score = score - adjustment
    # Clamp to 0-100
    score = max(0, min(100, score))
    return str(score)


def compare_quality_side(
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
) -> tuple[str, int]:
    comparison = compare_quality(
        local_width,
        local_height,
        local_codec,
        local_bitrate,
        local_audio_channels,
        local_has_subtitles,
        local_file_size,
        compare_width,
        compare_height,
        compare_codec,
        compare_bitrate,
        compare_audio_channels,
        compare_has_subtitles,
        compare_file_size,
        weights=weights,
        local_path=local_path,
        compare_path=compare_path,
    )
    return comparison.direction, comparison.points_difference


def format_audio(channels: int | None, bitrate: int | None) -> str:
    if channels and bitrate:
        return f"{channels} @ {bitrate / 1_000_000:.1f}Mbps"
    if channels:
        return str(channels)
    if bitrate:
        return f"{bitrate / 1_000_000:.1f}Mbps"
    return ""


def expand_to_display_rows(db_rows: list[tuple], row_offset: int) -> list[tuple]:
    """Expand comparison records into the paired rows used by the grid."""
    column = COMPARE_RESULT_COLUMN_INDEX
    display_rows = []
    for row_index, row in enumerate(db_rows):
        row_num = row_offset + row_index + 1
        status = row[column["status"]]
        match_score = row[column["match_score"]]
        confidence = row[column["confidence"]]
        local_file_path = row[column["local_file_path"]]
        compare_file_path = row[column["compare_file_path"]]
        local_missing = not local_file_path
        compare_missing = not compare_file_path

        local_title = row[column["local_title"]]
        local_width = row[column["local_width"]]
        local_height = row[column["local_height"]]
        local_codec = row[column["local_codec"]]
        local_bitrate = row[column["local_bitrate"]]
        local_audio_ch = row[column["local_audio_channels"]]
        local_audio_br = row[column["local_audio_bitrate"]]
        local_subs = row[column["local_has_subtitles"]]
        local_size = row[column["local_file_size"]]

        compare_title = row[column["compare_title"]]
        compare_width = row[column["compare_width"]]
        compare_height = row[column["compare_height"]]
        compare_codec = row[column["compare_codec"]]
        compare_bitrate = row[column["compare_bitrate"]]
        compare_audio_ch = row[column["compare_audio_channels"]]
        compare_audio_br = row[column["compare_audio_bitrate"]]
        compare_subs = row[column["compare_has_subtitles"]]
        compare_size = row[column["compare_file_size"]]

        quality_side = "equal"
        points_diff = 0
        if not local_missing and not compare_missing:
            quality_side, points_diff = compare_quality_side(
                local_width,
                local_height,
                local_codec,
                local_bitrate,
                local_audio_ch,
                local_subs,
                local_size,
                compare_width,
                compare_height,
                compare_codec,
                compare_bitrate,
                compare_audio_ch,
                compare_subs,
                compare_size,
                local_path=local_file_path,
                compare_path=compare_file_path,
            )

        display_rows.append(
            (
                f"{row_num}L",
                local_title or "",
                format_file_size(local_size) if not local_missing else "",
                status,
                format_score(
                    match_score, confidence, quality_side, points_diff, status
                ),
                format_resolution(local_width, local_height)
                if not local_missing
                else "",
                local_codec or "",
                format_bitrate(local_bitrate) if not local_missing else "",
                format_audio(local_audio_ch, local_audio_br)
                if not local_missing
                else "",
                "Yes" if local_subs else "",
                format_file_extension(local_file_path) if not local_missing else "",
            )
        )

        compare_quality_side_value = quality_side
        if quality_side == "local":
            compare_quality_side_value = "compare"
        elif quality_side == "compare":
            compare_quality_side_value = "local"
        display_rows.append(
            (
                f"{row_num}C",
                compare_title or "",
                format_file_size(compare_size) if not compare_missing else "",
                status,
                format_score(
                    match_score,
                    confidence,
                    compare_quality_side_value,
                    points_diff,
                    status,
                ),
                format_resolution(compare_width, compare_height)
                if not compare_missing
                else "",
                compare_codec or "",
                format_bitrate(compare_bitrate) if not compare_missing else "",
                format_audio(compare_audio_ch, compare_audio_br)
                if not compare_missing
                else "",
                "Yes" if compare_subs else "",
                format_file_extension(compare_file_path) if not compare_missing else "",
            )
        )
    return display_rows
