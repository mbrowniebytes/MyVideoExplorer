"""Tests for CompareService — fuzzy matching, quality scoring, and comparison."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import duckdb
import pytest

from MyVideoExplorer.compare.compare_service import CompareService
from MyVideoExplorer.compare.media_file_meta import MediaFileMeta


class TestCompareServiceCodecRank:
    """Test _codec_rank static method."""

    def test_codec_rank_av1_should_return_six(self):
        assert CompareService._codec_rank("av1") == 6
        assert CompareService._codec_rank("av01.0.08M.08") == 6
        assert CompareService._codec_rank("av2") == 7
        assert CompareService._codec_rank("av02") == 7

    def test_codec_rank_h264_avc_should_return_five(self):
        assert CompareService._codec_rank("h264") == 5
        assert CompareService._codec_rank("avc") == 5
        assert CompareService._codec_rank("x264") == 5

    def test_codec_rank_h265_hevc_should_return_four(self):
        assert CompareService._codec_rank("h265") == 4
        assert CompareService._codec_rank("hevc") == 4
        assert CompareService._codec_rank("hev1") == 4
        assert CompareService._codec_rank("hvc1") == 4
        assert CompareService._codec_rank("x265") == 4

    def test_codec_rank_container_formats_should_require_path_fallback(self):
        assert CompareService._codec_rank("mp4") == 0
        assert CompareService._codec_rank("avi") == 0
        assert CompareService._codec_rank(None, "movie.mkv") == 3
        assert CompareService._codec_rank(None, "movie.mp4") == 2
        assert CompareService._codec_rank(None, "movie.avi") == 1

    def test_codec_rank_unlisted_codec_should_return_zero(self):
        assert CompareService._codec_rank(None) == 0
        assert CompareService._codec_rank(None, "movie.mov") == 0

    def test_codec_rank_unknown_should_return_0(self):
        assert CompareService._codec_rank("vp9") == 0
        assert CompareService._codec_rank(None) == 0
        assert CompareService._codec_rank("") == 0


class TestCompareServiceQualityScore:
    """Test _quality_comparison method (direction)."""

    @pytest.fixture
    def service(self, tmp_path):
        return CompareService()

    def test_quality_comparison_higher_resolution_should_be_better(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=3840,
            height=2160,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "local"

    def test_quality_comparison_lower_resolution_should_be_worse(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=3840,
            height=2160,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "compare"

    def test_quality_comparison_larger_file_size_should_be_better(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=2000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "local"

    def test_quality_comparison_small_file_size_diff_should_be_better(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1100000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "local"

    def test_quality_comparison_better_codec_should_be_better(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h265",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "local"

    def test_quality_comparison_more_audio_channels_should_be_better(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=8,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "local"

    def test_quality_comparison_subtitles_should_be_better(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=True,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "local"

    def test_quality_comparison_identical_should_be_match(self, service):
        local = MediaFileMeta(
            file_path="/local/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        compare = MediaFileMeta(
            file_path="/compare/movie.mp4",
            title="Movie",
            year=2020,
            file_size=1000000,
            width=1920,
            height=1080,
            codec="h264",
            bitrate=10000000,
            audio_channels=6,
            audio_bitrate=640000,
            has_subtitles=False,
        )
        assert service._quality_comparison(local, compare).direction == "equal"

    def test_quality_comparison_returns_direction_and_points_should_preserve_contract(
        self,
    ):
        local = MediaFileMeta(
            file_path="/local/movie.mkv",
            title="Movie",
            year=None,
            file_size=None,
            width=3840,
            height=2160,
            codec="h264",
            bitrate=None,
            audio_channels=None,
            audio_bitrate=None,
            has_subtitles=False,
        )
        compare = replace(
            local,
            file_path="/compare/movie.mkv",
            width=1920,
            height=1080,
            codec="av1",
        )

        quality = CompareService._quality_comparison(local, compare)
        reverse_quality = CompareService._quality_comparison(compare, local)
        missing_quality = CompareService._quality_comparison(
            replace(local, width=None, height=None, codec=None),
            replace(compare, width=None, height=None, codec=None),
        )
        alias_quality = CompareService._quality_comparison(
            replace(local, width=1920, height=1080, codec="H264"),
            replace(compare, width=1920, height=1080, codec="avc"),
        )

        # Resolution favors local (4K vs 1080p), codec favors compare (av1 > h264);
        # equal 25/25 weights cancel, priority resolves to resolution.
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


class TestCompareServiceDetermineStatus:
    """Test _determine_status method with stricter match logic."""

    @pytest.fixture
    def service(self, tmp_path):
        return CompareService()

    def _identical_files(self):
        """Return two identical MediaFileMeta instances."""
        return (
            MediaFileMeta(
                file_path="/local/movie.mp4",
                title="Movie",
                year=2020,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            ),
            MediaFileMeta(
                file_path="/compare/movie.mp4",
                title="Movie",
                year=2020,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            ),
        )

    def test_determine_status_all_stats_match_should_be_match(self, service):
        """Score >= 80 with all stats identical should return 'match'."""
        local, compare = self._identical_files()
        assert service._determine_status(100, local, compare) == "match"

    def test_determine_status_file_size_differs_should_be_similar(self, service):
        """Score >= 80 with file size differing should return 'similar'."""
        local, compare = self._identical_files()
        compare = replace(compare, file_size=2000000)
        assert service._determine_status(100, local, compare) == "similar"

    def test_determine_status_codec_differs_should_be_similar(self, service):
        """Score >= 80 with codec differing should return 'similar'."""
        local, compare = self._identical_files()
        compare = replace(compare, codec="h265")
        assert service._determine_status(100, local, compare) == "similar"

    def test_determine_status_resolution_differs_should_be_similar(self, service):
        """Score >= 80 with resolution differing should return 'similar'."""
        local, compare = self._identical_files()
        compare = replace(compare, width=3840, height=2160)
        assert service._determine_status(100, local, compare) == "similar"

    def test_determine_status_bitrate_differs_should_be_similar(self, service):
        """Score >= 80 with bitrate differing should return 'similar'."""
        local, compare = self._identical_files()
        compare = replace(compare, bitrate=20000000)
        assert service._determine_status(100, local, compare) == "similar"

    def test_determine_status_audio_differs_should_be_similar(self, service):
        """Score >= 80 with audio channels differing should return 'similar'."""
        local, compare = self._identical_files()
        compare = replace(compare, audio_channels=8)
        assert service._determine_status(100, local, compare) == "similar"

    def test_determine_status_subtitles_differs_should_be_similar(self, service):
        """Score >= 80 with subtitles differing should return 'similar'."""
        local, compare = self._identical_files()
        compare = replace(compare, has_subtitles=True)
        assert service._determine_status(100, local, compare) == "similar"

    def test_determine_status_low_score_should_be_similar(self, service):
        """Score < 80 should always return 'similar'."""
        local, compare = self._identical_files()
        assert service._determine_status(50, local, compare) == "similar"


class TestCompareServiceFuzzyMatch:
    """Test _fuzzy_match_titles method."""

    @pytest.fixture
    def service(self, tmp_path):
        return CompareService()

    @staticmethod
    def _media_file(file_path: str, title: str, year: int | None) -> MediaFileMeta:
        return MediaFileMeta(
            file_path=file_path,
            title=title,
            year=year,
            file_size=None,
            width=None,
            height=None,
            codec=None,
            bitrate=None,
            audio_channels=None,
            audio_bitrate=None,
            has_subtitles=False,
        )

    def test_fuzzy_match_when_choice_cache_is_disabled_should_use_fallback(
        self, service, monkeypatch
    ):
        monkeypatch.setattr(
            "MyVideoExplorer.compare.compare_service._MAX_PRECOMPUTED_TITLE_CHOICE_ENTRIES",
            0,
        )
        local = [self._media_file("/local/movie.mkv", "The Dark Knight", 2008)]
        compare = [self._media_file("/compare/movie.mkv", "The Dark Knight", 2008)]

        results = service._fuzzy_match_titles(local, compare)

        assert len(results) == 1
        assert results[0].local_file_path == "/local/movie.mkv"
        assert results[0].compare_file_path == "/compare/movie.mkv"
        assert results[0].match_score == 100

    def test_fuzzy_match_duplicate_titles_should_pair_matching_years_independent_of_input_order(
        self, service
    ):
        local = [
            self._media_file("/local/thing-1982.mkv", "The Thing", 1982),
            self._media_file("/local/thing-2011.mkv", "The Thing", 2011),
        ]
        compare = [
            self._media_file("/compare/thing-2011.mkv", "The Thing", 2011),
            self._media_file("/compare/thing-1982.mkv", "The Thing", 1982),
        ]

        results = service._fuzzy_match_titles(local, compare)

        assert {
            (result.local_file_path, result.compare_file_path)
            for result in results
            if result.local_file_path and result.compare_file_path
        } == {
            ("/local/thing-1982.mkv", "/compare/thing-1982.mkv"),
            ("/local/thing-2011.mkv", "/compare/thing-2011.mkv"),
        }
        permuted_results = service._fuzzy_match_titles(
            list(reversed(local)), list(reversed(compare))
        )
        assert [
            (result.local_file_path, result.compare_file_path)
            for result in permuted_results
            if result.local_file_path and result.compare_file_path
        ] == [
            ("/local/thing-1982.mkv", "/compare/thing-1982.mkv"),
            ("/local/thing-2011.mkv", "/compare/thing-2011.mkv"),
        ]

    def test_fuzzy_match_equal_score_duplicates_should_use_stable_paths(self, service):
        local = [
            self._media_file("/local/z.mkv", "Movie", 2020),
            self._media_file("/local/a.mkv", "Movie", 2020),
        ]
        compare = [
            self._media_file("/compare/z.mkv", "Movie", 2020),
            self._media_file("/compare/a.mkv", "Movie", 2020),
        ]

        results = service._fuzzy_match_titles(local, compare)

        assert [
            (result.local_file_path, result.compare_file_path)
            for result in results
            if result.local_file_path and result.compare_file_path
        ] == [
            ("/local/a.mkv", "/compare/a.mkv"),
            ("/local/z.mkv", "/compare/z.mkv"),
        ]

    def test_fuzzy_match_duplicate_titles_with_missing_year_should_prefer_known_year(
        self, service
    ):
        local = [self._media_file("/local/movie.mkv", "Movie", 2020)]
        compare = [
            self._media_file("/compare/movie-unknown-year.mkv", "Movie", None),
            self._media_file("/compare/movie-2020.mkv", "Movie", 2020),
        ]

        results = service._fuzzy_match_titles(local, compare)

        assert [
            (result.local_file_path, result.compare_file_path)
            for result in results
            if result.local_file_path and result.compare_file_path
        ] == [("/local/movie.mkv", "/compare/movie-2020.mkv")]
        assert [
            result.compare_file_path for result in results if not result.local_file_path
        ] == ["/compare/movie-unknown-year.mkv"]

    def test_fuzzy_match_score_at_threshold_should_match_but_lower_score_should_not(
        self, service
    ):
        local = [
            self._media_file("/local/threshold.mkv", "abcdefg", None),
            self._media_file("/local/below-threshold.mkv", "abcdefgh", None),
        ]
        compare = [self._media_file("/compare/movie.mkv", "abc", None)]

        results = service._fuzzy_match_titles(local, compare)

        matches = [
            result
            for result in results
            if result.local_file_path and result.compare_file_path
        ]
        assert [
            (result.local_file_path, result.compare_file_path, result.match_score)
            for result in matches
        ] == [
            ("/local/threshold.mkv", "/compare/movie.mkv", 60),
        ]
        assert [
            result.local_file_path for result in results if result.status == "missing"
        ] == ["/local/below-threshold.mkv"]

    def test_fuzzy_match_exact_titles_should_match(self, service):
        local = [
            MediaFileMeta(
                file_path="/local/movie.mp4",
                title="The Dark Knight",
                year=2008,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        compare = [
            MediaFileMeta(
                file_path="/compare/movie.mp4",
                title="The Dark Knight",
                year=2008,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        results = service._fuzzy_match_titles(local, compare)
        assert len(results) == 1
        assert results[0].match_score == 100
        assert results[0].status == "match"

    def test_fuzzy_match_reordered_words_should_match(self, service):
        local = [
            MediaFileMeta(
                file_path="/local/movie.mp4",
                title="The Dark Knight",
                year=2008,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        compare = [
            MediaFileMeta(
                file_path="/compare/movie.mp4",
                title="Dark Knight The",
                year=2008,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        results = service._fuzzy_match_titles(local, compare)
        assert len(results) == 1
        assert results[0].match_score >= 80
        assert results[0].status in ("match", "better", "worse")

    def test_fuzzy_match_similar_titles_should_be_similar(self, service):
        local = [
            MediaFileMeta(
                file_path="/local/movie.mp4",
                title="Inception",
                year=2010,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        compare = [
            MediaFileMeta(
                file_path="/compare/movie.mp4",
                title="Inception 2010",
                year=2010,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        results = service._fuzzy_match_titles(local, compare)
        assert len(results) == 1
        # Inception vs Inception 2010 should match with high score
        assert results[0].match_score >= 60
        assert results[0].status in ("similar", "match", "better", "worse")

    def test_fuzzy_match_no_match_should_be_missing(self, service):
        local = [
            MediaFileMeta(
                file_path="/local/movie.mp4",
                title="Inception",
                year=2010,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        compare = [
            MediaFileMeta(
                file_path="/compare/movie.mp4",
                title="Blade Runner 2049",
                year=2017,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        results = service._fuzzy_match_titles(local, compare)
        # Both sides unmatched: 1 missing for local, 1 missing for compare
        assert len(results) == 2
        assert all(r.status == "missing" for r in results)
        assert all(r.match_score == 0 for r in results)

    def test_fuzzy_match_empty_compare_should_all_be_missing(self, service):
        local = [
            MediaFileMeta(
                file_path="/local/movie.mp4",
                title="Movie",
                year=2020,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        results = service._fuzzy_match_titles(local, [])
        assert len(results) == 1
        assert results[0].status == "missing"

    def test_fuzzy_match_empty_local_should_be_missing(self, service):
        """Compare files with no local match should produce 'missing' entries."""
        compare = [
            MediaFileMeta(
                file_path="/compare/movie.mp4",
                title="Movie",
                year=2020,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        results = service._fuzzy_match_titles([], compare)
        assert len(results) == 1
        assert results[0].status == "missing"
        assert results[0].local_file_path == ""
        assert results[0].compare_file_path == "/compare/movie.mp4"

    def test_fuzzy_match_unmatched_compare_should_be_missing(self, service):
        """Compare file with no local match should produce 'missing' entry."""
        local = [
            MediaFileMeta(
                file_path="/local/movie.mp4",
                title="The Dark Knight",
                year=2008,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            )
        ]
        compare = [
            MediaFileMeta(
                file_path="/compare/matched.mp4",
                title="The Dark Knight",
                year=2008,
                file_size=1000000,
                width=1920,
                height=1080,
                codec="h264",
                bitrate=10000000,
                audio_channels=6,
                audio_bitrate=640000,
                has_subtitles=False,
            ),
            MediaFileMeta(
                file_path="/compare/unmatched.mp4",
                title="Some Other Movie",
                year=2020,
                file_size=2000000,
                width=3840,
                height=2160,
                codec="h265",
                bitrate=20000000,
                audio_channels=8,
                audio_bitrate=1280000,
                has_subtitles=True,
            ),
        ]
        results = service._fuzzy_match_titles(local, compare)
        # Should have 2 results: 1 match + 1 missing (unmatched compare)
        assert len(results) == 2
        statuses = [r.status for r in results]
        assert "match" in statuses
        assert "missing" in statuses
        missing_result = next(r for r in results if r.status == "missing")
        assert missing_result.local_file_path == ""
        assert missing_result.compare_file_path == "/compare/unmatched.mp4"


class TestCompareServiceImportDb:
    """Test import_compare_db method."""

    def test_import_compare_db_should_copy_file(self, tmp_path):
        source = tmp_path / "source.db"
        source.write_text("test db content")

        service = CompareService(tmp_path)
        dest = service.import_compare_db(source, "test")

        assert dest.name == "compare_test.db"
        assert dest.exists()
        assert str(tmp_path) in str(dest.parent)
        assert dest.read_text() == "test db content"
        # Cleanup
        dest.unlink()

    def test_import_compare_db_should_keep_existing_destination_on_copy_failure(
        self, tmp_path, monkeypatch
    ):
        source = tmp_path / "source.db"
        source.write_text("source content")
        dest_dir = tmp_path / "tmp"
        dest_dir.mkdir()
        dest = dest_dir / "compare_test.db"
        dest.write_text("existing content")

        def partial_copy(_source, destination):
            Path(destination).write_text("partial content")
            raise OSError("copy failed")

        monkeypatch.setattr(
            "MyVideoExplorer.compare.compare_service.shutil.copy2", partial_copy
        )

        with pytest.raises(OSError, match="copy failed"):
            CompareService(tmp_path).import_compare_db(source, "test")

        assert dest.read_text() == "existing content"
        assert list(dest_dir.glob(".compare_test.db.*.tmp")) == []


class TestCompareServiceRunComparison:
    """Test run_comparison end-to-end with test databases."""

    def test_load_media_files_should_close_connection_after_query_failure(
        self, tmp_path, monkeypatch
    ):
        db_path = tmp_path / "query_failure.db"
        connection = duckdb.connect(str(db_path))
        connection.close()

        original_connect = duckdb.connect
        connections = []

        class FailingConnection:
            def __init__(self, database_connection: Any) -> None:
                self._database_connection = database_connection
                self.closed = False

            def execute(self, query: str, *args: Any, **kwargs: Any) -> Any:
                raise RuntimeError("injected media query failure")

            def close(self) -> None:
                self.closed = True
                self._database_connection.close()

        def connect_with_failure(path: str) -> FailingConnection:
            failing_connection = FailingConnection(original_connect(path))
            connections.append(failing_connection)
            return failing_connection

        monkeypatch.setattr(duckdb, "connect", connect_with_failure)

        with pytest.raises(RuntimeError, match="injected media query failure"):
            CompareService()._load_media_files(db_path)

        assert len(connections) == 1
        assert connections[0].closed

    @pytest.mark.parametrize("failure_point", ["create", "second_insert"])
    def test_materialize_results_failure_should_preserve_previous_results(
        self, local_test_db, compare_test_db, monkeypatch, failure_point
    ):
        service = CompareService()
        service.run_comparison(Path(local_test_db), Path(compare_test_db))
        replacement_results = service._fuzzy_match_titles(
            service._load_media_files(Path(local_test_db)),
            service._load_media_files(Path(compare_test_db)),
        )
        assert replacement_results
        replacement_results = [replacement_results[0], replacement_results[0]]

        compare_path = Path(compare_test_db)
        original_connect = duckdb.connect
        connection = original_connect(str(compare_path))
        previous_rows = connection.execute(
            "SELECT row_id, local_file_path, compare_file_path "
            "FROM compare_results ORDER BY row_id"
        ).fetchall()
        connection.close()

        connections = []

        class FaultInjectingConnection:
            def __init__(self, database_connection: Any) -> None:
                self._database_connection = database_connection
                self.closed = False
                self.insert_count = 0

            def execute(self, query: str, *args: Any, **kwargs: Any) -> Any:
                normalized_query = " ".join(query.split()).upper()
                if failure_point == "create" and normalized_query.startswith(
                    "CREATE TABLE COMPARE_RESULTS"
                ):
                    raise RuntimeError("injected replacement failure")
                if normalized_query.startswith("INSERT INTO COMPARE_RESULTS"):
                    self.insert_count += 1
                    if failure_point == "second_insert" and self.insert_count == 2:
                        raise RuntimeError("injected replacement failure")
                return self._database_connection.execute(query, *args, **kwargs)

            def close(self) -> None:
                self.closed = True
                self._database_connection.close()

        def connect_with_failure(path: str) -> FaultInjectingConnection:
            tracked_connection = FaultInjectingConnection(original_connect(path))
            connections.append(tracked_connection)
            return tracked_connection

        monkeypatch.setattr(duckdb, "connect", connect_with_failure)
        try:
            with pytest.raises(RuntimeError, match="injected replacement failure"):
                service._materialize_results(compare_path, replacement_results)
        finally:
            monkeypatch.setattr(duckdb, "connect", original_connect)

        connection = original_connect(str(compare_path))
        table_exists_row = connection.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_name = 'compare_results'"
        ).fetchone()
        assert table_exists_row is not None
        table_exists = table_exists_row[0]
        actual_rows = (
            connection.execute(
                "SELECT row_id, local_file_path, compare_file_path "
                "FROM compare_results ORDER BY row_id"
            ).fetchall()
            if table_exists
            else None
        )
        connection.close()

        assert actual_rows == previous_rows
        assert len(connections) == 1
        assert connections[0].closed

    def test_materialize_results_should_replace_rows_and_allow_empty_results(
        self, local_test_db, compare_test_db
    ):
        service = CompareService()
        service.run_comparison(Path(local_test_db), Path(compare_test_db))
        results = service._fuzzy_match_titles(
            service._load_media_files(Path(local_test_db)),
            service._load_media_files(Path(compare_test_db)),
        )

        service._materialize_results(
            Path(compare_test_db), [replace(results[0], local_title="Replacement")]
        )
        connection = duckdb.connect(compare_test_db)
        replacement_row = connection.execute(
            "SELECT local_title FROM compare_results"
        ).fetchone()
        connection.close()
        assert replacement_row is not None
        replacement_title = replacement_row[0]
        assert replacement_title == "Replacement"

        service._materialize_results(Path(compare_test_db), [])
        connection = duckdb.connect(compare_test_db)
        result_count_row = connection.execute(
            "SELECT COUNT(*) FROM compare_results"
        ).fetchone()
        connection.close()
        assert result_count_row is not None
        result_count = result_count_row[0]
        assert result_count == 0

    def test_run_comparison_should_match_titles_and_materialize(
        self, local_test_db, compare_test_db
    ):
        service = CompareService()
        count = service.run_comparison(Path(local_test_db), Path(compare_test_db))

        assert count > 0

        conn = duckdb.connect(compare_test_db)
        rows = conn.execute("SELECT * FROM compare_results ORDER BY row_id").fetchall()
        conn.close()

        assert len(rows) == count

    def test_run_comparison_should_include_missing_entries(
        self, local_test_db, compare_test_db
    ):
        service = CompareService()
        service.run_comparison(Path(local_test_db), Path(compare_test_db))

        conn = duckdb.connect(compare_test_db)
        rows = conn.execute(
            "SELECT status FROM compare_results WHERE status = 'missing'"
        ).fetchall()
        conn.close()

        # Interstellar has no match in compare DB
        assert len(rows) >= 1

    def test_run_comparison_should_include_matched_entries(
        self, local_test_db, compare_test_db
    ):
        service = CompareService()
        service.run_comparison(Path(local_test_db), Path(compare_test_db))

        conn = duckdb.connect(compare_test_db)
        # With stricter match logic, matched entries may be 'similar' if stats differ
        rows = conn.execute(
            "SELECT status FROM compare_results WHERE status IN ('match', 'better', 'worse', 'similar')"
        ).fetchall()
        conn.close()

        # Dark Knight, Inception, Pulp Fiction should produce matched entries
        assert len(rows) >= 1

    def test_run_comparison_should_create_compare_results_table(
        self, local_test_db, compare_test_db
    ):
        service = CompareService()
        service.run_comparison(Path(local_test_db), Path(compare_test_db))

        conn = duckdb.connect(compare_test_db)
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        table_names = [t[0] for t in tables]
        conn.close()

        assert "compare_results" in table_names

    def test_run_comparison_empty_dbs_should_return_zero(self, tmp_path):
        local_db = str(tmp_path / "empty_local.db")
        compare_db = str(tmp_path / "empty_compare.db")

        from MyVideoExplorer.db.db_scan import DbScanUtil

        DbScanUtil(local_db)
        DbScanUtil(compare_db)

        service = CompareService()
        count = service.run_comparison(Path(local_db), Path(compare_db))
        assert count == 0
