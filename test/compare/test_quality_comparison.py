from __future__ import annotations

from typing import Any

import pytest

from MyVideoExplorer.compare.quality_comparison import (
    QualityComparison,
    codec_rank,
    compare_quality,
    normalize_codec,
)


def _compare_quality(**changes: Any) -> QualityComparison:
    values: dict[str, Any] = {
        "local_width": None,
        "local_height": None,
        "local_codec": None,
        "local_bitrate": None,
        "local_audio_channels": None,
        "local_has_subtitles": False,
        "local_file_size": None,
        "compare_width": None,
        "compare_height": None,
        "compare_codec": None,
        "compare_bitrate": None,
        "compare_audio_channels": None,
        "compare_has_subtitles": False,
        "compare_file_size": None,
        "local_path": None,
        "compare_path": None,
    }
    values.update(changes)
    return compare_quality(**values)


@pytest.mark.parametrize(
    ("differences", "expected_weight"),
    [
        ({"local_bitrate": 200, "compare_bitrate": 100}, 25),
        (
            {"local_audio_channels": 8, "compare_audio_channels": 6},
            15,
        ),
        (
            {
                "local_width": 3840,
                "local_height": 2160,
                "compare_width": 1920,
                "compare_height": 1080,
            },
            25,
        ),
        ({"local_codec": "av1", "compare_codec": "h264"}, 20),
        ({"local_file_size": 200, "compare_file_size": 100}, 10),
        ({"local_has_subtitles": True}, 5),
    ],
)
def test_compare_quality_should_apply_default_weight_per_criterion(
    differences, expected_weight
):
    comparison = _compare_quality(**differences)

    assert comparison.direction == "local"
    assert comparison.local_points == expected_weight
    assert comparison.compare_points == 0


def test_compare_quality_should_resolve_competing_criteria_by_weight():
    quality = _compare_quality(
        local_width=3840,
        local_height=2160,
        local_codec="h264",
        compare_width=1920,
        compare_height=1080,
        compare_codec="av1",
    )
    reverse_quality = _compare_quality(
        local_width=1920,
        local_height=1080,
        local_codec="av1",
        compare_width=3840,
        compare_height=2160,
        compare_codec="h264",
    )
    missing_quality = _compare_quality(
        local_width=None,
        local_height=None,
        local_codec=None,
        compare_width=None,
        compare_height=None,
        compare_codec=None,
    )
    alias_quality = _compare_quality(
        local_width=1920,
        local_height=1080,
        local_codec="H264",
        compare_width=1920,
        compare_height=1080,
        compare_codec="avc",
    )

    assert (quality.direction, quality.local_points, quality.compare_points) == (
        "local",
        25,
        20,
    )
    assert quality.points_difference == 5
    assert (
        reverse_quality.direction,
        reverse_quality.local_points,
        reverse_quality.compare_points,
    ) == ("compare", 20, 25)
    assert (
        missing_quality.direction,
        missing_quality.local_points,
        missing_quality.compare_points,
    ) == ("equal", 0, 0)
    assert (
        alias_quality.direction,
        alias_quality.local_points,
        alias_quality.compare_points,
    ) == ("equal", 0, 0)


@pytest.mark.parametrize(
    ("criterion", "differences"),
    [
        ("bitrate", {"local_bitrate": 200, "compare_bitrate": 100}),
        (
            "audio_channels",
            {"local_audio_channels": 8, "compare_audio_channels": 6},
        ),
        (
            "resolution",
            {
                "local_width": 3840,
                "local_height": 2160,
                "compare_width": 1920,
                "compare_height": 1080,
            },
        ),
        ("codec", {"local_codec": "av1", "compare_codec": "h264"}),
        ("file_size", {"local_file_size": 200, "compare_file_size": 100}),
        ("subtitles", {"local_has_subtitles": True}),
    ],
)
def test_compare_quality_should_apply_configured_weight_per_criterion(
    criterion, differences
):
    comparison = _compare_quality(**differences, weights={criterion: 23})

    assert comparison.local_points == 23


def _criterion_difference(criterion: str, better_side: str) -> dict:
    differences = {
        "bitrate": {"local_bitrate": 200, "compare_bitrate": 100},
        "audio_channels": {
            "local_audio_channels": 8,
            "compare_audio_channels": 6,
        },
        "resolution": {
            "local_width": 3840,
            "local_height": 2160,
            "compare_width": 1920,
            "compare_height": 1080,
        },
        "codec": {"local_codec": "av1", "compare_codec": "h264"},
        "file_size": {"local_file_size": 200, "compare_file_size": 100},
        "subtitles": {"local_has_subtitles": True},
    }[criterion]
    if better_side == "local":
        return differences
    if criterion == "subtitles":
        return {"compare_has_subtitles": True}
    return {
        ("compare_" if key.startswith("local_") else "local_")
        + key.split("_", maxsplit=1)[1]: value
        for key, value in differences.items()
    }


@pytest.mark.parametrize(
    ("earlier_criterion", "later_criterion"),
    [
        ("bitrate", "resolution"),
        ("resolution", "codec"),
        ("codec", "audio_channels"),
        ("audio_channels", "file_size"),
        ("file_size", "subtitles"),
    ],
)
def test_compare_quality_should_use_priority_for_balanced_weights(
    earlier_criterion, later_criterion
):
    differences = _criterion_difference(earlier_criterion, "local")
    differences.update(_criterion_difference(later_criterion, "compare"))
    comparison = _compare_quality(
        **differences,
        weights={earlier_criterion: 7, later_criterion: 7},
    )

    assert comparison.direction == "local"
    assert comparison.points_difference == 1


def test_compare_quality_should_ignore_zero_weight_criteria():
    comparison = _compare_quality(
        local_bitrate=200,
        compare_bitrate=100,
        weights={"bitrate": 0},
    )

    assert comparison.direction == "equal"
    assert comparison.points_difference == 0


@pytest.mark.parametrize(
    ("codec", "expected_rank"),
    [
        ("av2", 7),
        ("av02", 7),
        ("av1", 6),
        ("av01", 6),
        ("libaom-av1", 6),
        ("h264", 5),
        ("H.264", 5),
        ("avc1", 5),
        ("x264", 5),
        ("h265", 4),
        ("H.265", 4),
        ("hevc", 4),
        ("hev1", 4),
        ("hvc1", 4),
        ("x265", 4),
    ],
)
def test_codec_rank_should_normalize_video_codec_aliases(codec, expected_rank):
    assert codec_rank(codec) == expected_rank


@pytest.mark.parametrize(
    ("codec", "file_path", "expected_codec"),
    [
        ("AV1", None, "av1"),
        ("av02", None, "av2"),
        ("AVC1", None, "h264"),
        ("HEV1", None, "h265"),
        (None, "movie.mp4", "mp4"),
        ("", "movie.avi", "avi"),
        (None, "movie.mkv", "mkv"),
        ("vp9", "movie.mp4", None),
    ],
)
def test_normalize_codec_should_normalize_aliases_and_fallback_to_supported_containers(
    codec, file_path, expected_codec
):
    assert normalize_codec(codec, file_path) == expected_codec


def test_codec_rank_should_order_video_codecs_and_container_fallbacks():
    assert (
        codec_rank("av2") > codec_rank("av1") > codec_rank("h264") > codec_rank("h265")
    )
    assert codec_rank("h265") > codec_rank(None, "movie.mkv")
    assert codec_rank(None, "movie.mkv") > codec_rank(None, "movie.mp4")
    assert codec_rank(None, "movie.mp4") > codec_rank(None, "movie.avi")
    assert codec_rank("vp9", "movie.avi") == 0
    assert codec_rank("mp4", "movie.mp4") == 0
    assert codec_rank("avi", "movie.avi") == 0


def test_compare_quality_should_use_container_fallback_only_without_codec_metadata():
    comparison = _compare_quality(
        local_path="local/movie.mp4",
        compare_path="compare/movie.avi",
    )

    assert comparison.direction == "local"
    assert comparison.points_difference == 20


def test_compare_quality_should_not_penalize_unknown_codec_against_known_codec():
    comparison = _compare_quality(local_codec="av1", compare_codec="vp9")

    assert comparison.direction == "equal"
    assert comparison.points_difference == 0


def test_compare_quality_should_ignore_incomparable_missing_metadata():
    comparison = _compare_quality(
        local_width=3840,
        local_height=None,
        compare_width=1920,
        compare_height=1080,
        local_bitrate=20_000_000,
        compare_bitrate=None,
        local_audio_channels=8,
        compare_audio_channels=None,
        local_file_size=1_000_000,
        compare_file_size=None,
        local_codec="av1",
        compare_codec=None,
        local_has_subtitles=True,
        compare_has_subtitles=None,
    )

    assert comparison.direction == "equal"
    assert comparison.points_difference == 0


def test_compare_quality_should_keep_identical_specs_equal():
    comparison = _compare_quality(
        local_width=1920,
        local_height=1080,
        compare_width=1920,
        compare_height=1080,
        local_codec="avc1",
        compare_codec="h264",
        local_bitrate=10_000_000,
        compare_bitrate=10_000_000,
        local_audio_channels=6,
        compare_audio_channels=6,
        local_has_subtitles=True,
        compare_has_subtitles=True,
        local_file_size=1_000_000,
        compare_file_size=1_000_000,
    )

    assert comparison.direction == "equal"
    assert comparison.points_difference == 0
