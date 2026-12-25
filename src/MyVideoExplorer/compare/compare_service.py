from __future__ import annotations

import heapq
import logging
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import duckdb
from rapidfuzz import fuzz, process

from MyVideoExplorer.compare.compare_result_schema import (
    COMPARE_RESULT_VALUE_COLUMNS,
    CREATE_COMPARE_RESULTS_SQL,
    INSERT_COMPARE_RESULTS_SQL,
)
from MyVideoExplorer.compare.quality_comparison import (
    QualityComparison,
    codec_rank,
    compare_quality,
)

_logger = logging.getLogger(__name__)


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


_MediaFileSortKey = tuple[str, str, str, str, int, int]
_MatchPriority = tuple[float, int, int, _MediaFileSortKey, _MediaFileSortKey]
_MatchCandidate = tuple[_MatchPriority, int, int, float]
_MAX_PRECOMPUTED_TITLE_CHOICE_ENTRIES = 500_000


def build_compare_result(
    *,
    local: MediaFileMeta | None,
    compare: MediaFileMeta | None,
    match_score: int,
    status: str,
    confidence: float,
) -> CompareResult:
    """Single factory for CompareResult rows, including unmatched 'missing' rows."""
    return CompareResult(
        local_title=local.title if local else "",
        compare_title=compare.title if compare else "",
        local_file_path=local.file_path if local else "",
        compare_file_path=compare.file_path if compare else "",
        match_score=match_score,
        status=status,
        confidence=confidence,
        local_width=local.width if local else None,
        local_height=local.height if local else None,
        local_codec=local.codec if local else None,
        local_bitrate=local.bitrate if local else None,
        local_audio_channels=local.audio_channels if local else None,
        local_audio_bitrate=local.audio_bitrate if local else None,
        local_has_subtitles=local.has_subtitles if local else False,
        local_file_size=local.file_size if local else None,
        compare_width=compare.width if compare else None,
        compare_height=compare.height if compare else None,
        compare_codec=compare.codec if compare else None,
        compare_bitrate=compare.bitrate if compare else None,
        compare_audio_channels=compare.audio_channels if compare else None,
        compare_audio_bitrate=compare.audio_bitrate if compare else None,
        compare_has_subtitles=compare.has_subtitles if compare else False,
        compare_file_size=compare.file_size if compare else None,
    )


class CompareService:
    """Core service for comparing media files between two DuckDB sources."""

    def __init__(self, base_dir: Path = Path()) -> None:
        """Initialize the compare service.

        Args:
            base_dir: Base directory for importing compare databases.
        """
        self._base_dir = base_dir

    def import_compare_db(self, source_path: Path, media_name: str) -> Path:
        """Copy a source DuckDB file to the compare directory.

        Args:
            source_path: Path to the source DuckDB file.
            media_name: Name used to identify the compare database.

        Returns:
            Path to the copied compare database.
        """
        tmp_dir = self._base_dir / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        dest = tmp_dir / f"compare_{media_name}.db"
        with tempfile.NamedTemporaryFile(
            dir=tmp_dir, prefix=f".{dest.name}.", suffix=".tmp", delete=False
        ) as temp_file:
            temp_dest = Path(temp_file.name)
        try:
            shutil.copy2(source_path, temp_dest)
            temp_dest.replace(dest)
        finally:
            temp_dest.unlink(missing_ok=True)
        return dest

    def run_comparison(
        self,
        local_db_path: Path,
        compare_db_path: Path,
    ) -> int:
        """Run comparison between local and compare databases.

        Args:
            local_db_path: Path to the local DuckDB database.
            compare_db_path: Path to the imported compare database.

        Returns:
            Number of comparison results materialized.
        """
        local_files = self._load_media_files(local_db_path)
        compare_files = self._load_media_files(compare_db_path)

        results = self._fuzzy_match_titles(local_files, compare_files)
        self._materialize_results(compare_db_path, results)
        return len(results)

    def _load_media_files(self, db_path: Path) -> list[MediaFileMeta]:
        """Load media files with metadata from a DuckDB database.

        Args:
            db_path: Path to the DuckDB database.

        Returns:
            List of media file metadata.
        """
        conn = duckdb.connect(str(db_path))
        query = """
            SELECT
                mf.file_path,
                mf.title,
                mf.year,
                mf.file_size,
                vf.width,
                vf.height,
                vf.codec_name,
                vf.bitrate,
                af.audio_channels,
                af.audio_bitrate,
                sf.has_subtitles
            FROM media_file mf
            LEFT JOIN (
                SELECT media_file_id, width, height, codec_name, bitrate
                FROM media_file_video
                WHERE stream_index = 0
            ) vf ON mf.id = vf.media_file_id
            LEFT JOIN (
                SELECT media_file_id, MAX(channels) AS audio_channels, MAX(bitrate) AS audio_bitrate
                FROM media_file_audio
                GROUP BY media_file_id
            ) af ON mf.id = af.media_file_id
            LEFT JOIN (
                SELECT media_file_id, TRUE AS has_subtitles
                FROM media_file_subtitle
                GROUP BY media_file_id
            ) sf ON mf.id = sf.media_file_id
        """
        try:
            rows = conn.execute(query).fetchall()
        finally:
            conn.close()

        results = []
        for row in rows:
            results.append(
                MediaFileMeta(
                    file_path=row[0] or "",
                    title=row[1] or "",
                    year=row[2],
                    file_size=row[3],
                    width=row[4],
                    height=row[5],
                    codec=row[6],
                    bitrate=row[7],
                    audio_channels=row[8],
                    audio_bitrate=row[9],
                    has_subtitles=row[10] or False,
                )
            )
        return results

    def _fuzzy_match_titles(
        self, local_files: list[MediaFileMeta], compare_files: list[MediaFileMeta]
    ) -> list[CompareResult]:
        """Match titles greedily with deterministic year and path tie-breaks.

        Candidates with title scores of at least 60 are considered in descending
        score order. Equal scores prefer equal known years, then candidates with
        an unknown year, then differing known years (nearest year first); stable
        file paths break any remaining ties. Each file is used at most once, and
        unmatched files are emitted as 'missing'.

        Candidate scores are still evaluated across both libraries, but a lazy
        heap stores only the best available candidate per local file instead of
        materializing the full candidate matrix. A candidate is rescored only
        when its compare file was already claimed by a higher-priority match.

        Args:
            local_files: List of local media files.
            compare_files: List of compare media files.

        Returns:
            List of comparison results.
        """

        def file_sort_key(media: MediaFileMeta) -> _MediaFileSortKey:
            return (
                media.file_path.casefold(),
                media.file_path,
                media.title.casefold(),
                media.title,
                int(media.year is None),
                media.year or 0,
            )

        local_files = sorted(local_files, key=file_sort_key)
        compare_files = sorted(compare_files, key=file_sort_key)
        local_keys = [file_sort_key(media) for media in local_files]
        compare_keys = [file_sort_key(media) for media in compare_files]
        results: list[CompareResult] = []
        matched_local_indices: set[int] = set()
        matched_compare_indices: set[int] = set()

        def year_priority_key(
            local_year: int | None, compare_year: int | None
        ) -> tuple[int, int]:
            if local_year is None or compare_year is None:
                return 1, 0
            if local_year == compare_year:
                return 0, 0
            return 2, abs(local_year - compare_year)

        def make_candidate(
            local_index: int, compare_index: int, score: float
        ) -> _MatchCandidate:
            local = local_files[local_index]
            compare = compare_files[compare_index]
            year_priority, year_distance = year_priority_key(local.year, compare.year)
            priority = (
                -score,
                year_priority,
                year_distance,
                local_keys[local_index],
                compare_keys[compare_index],
            )
            return priority, local_index, compare_index, score

        local_years = {media.year for media in local_files}
        choice_maps_by_year: dict[int | None, dict[int, str]] = {}
        if len(local_years) * len(compare_files) <= (
            _MAX_PRECOMPUTED_TITLE_CHOICE_ENTRIES
        ):
            compare_indices = range(len(compare_files))
            for local_year in local_years:
                ordered_compare_indices = sorted(
                    compare_indices,
                    key=lambda compare_index: (
                        *year_priority_key(
                            local_year, compare_files[compare_index].year
                        ),
                        compare_keys[compare_index],
                    ),
                )
                choice_maps_by_year[local_year] = {
                    compare_index: compare_files[compare_index].title
                    for compare_index in ordered_compare_indices
                }

        candidate_heap: list[_MatchCandidate] = []

        def queue_best_candidate(local_index: int) -> None:
            local = local_files[local_index]
            choices = choice_maps_by_year.get(local.year)
            if choices is not None:
                best_match = process.extractOne(
                    local.title,
                    choices,
                    scorer=fuzz.token_set_ratio,
                    score_cutoff=60,
                )
                if best_match is not None:
                    _, score, compare_index = best_match
                    heapq.heappush(
                        candidate_heap,
                        make_candidate(local_index, compare_index, score),
                    )
                return

            best_candidate: _MatchCandidate | None = None
            for compare_index, compare in enumerate(compare_files):
                if compare_index in matched_compare_indices:
                    continue

                score = fuzz.token_set_ratio(local.title, compare.title)
                if score < 60:
                    continue

                candidate = make_candidate(local_index, compare_index, score)
                if best_candidate is None or candidate[0] < best_candidate[0]:
                    best_candidate = candidate

            if best_candidate is not None:
                heapq.heappush(candidate_heap, best_candidate)

        for local_index in range(len(local_files)):
            queue_best_candidate(local_index)

        while candidate_heap:
            _, li, ci, score = heapq.heappop(candidate_heap)
            if li in matched_local_indices:
                continue
            if ci in matched_compare_indices:
                queue_best_candidate(li)
                continue

            for choices in choice_maps_by_year.values():
                choices.pop(ci, None)
            matched_local_indices.add(li)
            matched_compare_indices.add(ci)
            local = local_files[li]
            compare = compare_files[ci]
            status = self._determine_status(score, local, compare)
            confidence = score / 100.0
            results.append(
                build_compare_result(
                    local=local,
                    compare=compare,
                    match_score=int(score),
                    status=status,
                    confidence=confidence,
                )
            )

        # Add unmatched local files as 'missing' entries
        for li, local in enumerate(local_files):
            if li not in matched_local_indices:
                results.append(
                    build_compare_result(
                        local=local,
                        compare=None,
                        match_score=0,
                        status="missing",
                        confidence=0.0,
                    )
                )

        # Add compare files with no local match as 'missing' entries
        for ci, compare in enumerate(compare_files):
            if ci not in matched_compare_indices:
                results.append(
                    build_compare_result(
                        local=None,
                        compare=compare,
                        match_score=0,
                        status="missing",
                        confidence=0.0,
                    )
                )

        return results

    def _determine_status(
        self, score: float, local: MediaFileMeta, compare: MediaFileMeta
    ) -> str:
        """Determine the comparison status based on score and quality.

        'match' requires score >= 80 AND all stats to be identical.
        Any stat difference when score >= 80 yields 'similar'.
        Score < 80 also yields 'similar'.

        Args:
            score: Fuzzy match score (0-100).
            local: Local media file metadata.
            compare: Compare media file metadata.

        Returns:
            Status string: 'match', 'similar', or 'missing'.
        """
        if score >= 80:
            if self._all_stats_match(local, compare):
                return "match"
            # Any stat differs → 'similar', even with high score
            return "similar"
        return "similar"

    @staticmethod
    def _all_stats_match(local: MediaFileMeta, compare: MediaFileMeta) -> bool:
        """Check if all comparable stats between local and compare are identical.

        Args:
            local: Local media file metadata.
            compare: Compare media file metadata.

        Returns:
            True if all stats match exactly.
        """
        return (
            (local.file_size or 0) == (compare.file_size or 0)
            and (local.width or 0) == (compare.width or 0)
            and (local.height or 0) == (compare.height or 0)
            and (local.codec or "").lower() == (compare.codec or "").lower()
            and (local.bitrate or 0) == (compare.bitrate or 0)
            and (local.audio_channels or 0) == (compare.audio_channels or 0)
            and (local.audio_bitrate or 0) == (compare.audio_bitrate or 0)
            and local.has_subtitles == compare.has_subtitles
        )

    @staticmethod
    def _quality_comparison(
        local: MediaFileMeta, compare: MediaFileMeta
    ) -> QualityComparison:
        return compare_quality(
            local.width,
            local.height,
            local.codec,
            local.bitrate,
            local.audio_channels,
            local.has_subtitles,
            local.file_size,
            compare.width,
            compare.height,
            compare.codec,
            compare.bitrate,
            compare.audio_channels,
            compare.has_subtitles,
            compare.file_size,
            local_path=local.file_path,
            compare_path=compare.file_path,
        )

    @staticmethod
    def _codec_rank(codec: str | None, file_path: str | Path | None = None) -> int:
        """Return the ranking of a video codec.

        Args:
            codec: Video stream codec name.
            file_path: Optional path used only when codec metadata is absent.

        Returns:
            Rank value (higher is better).
        """
        return codec_rank(codec, file_path)

    def _materialize_results(
        self, compare_db_path: Path, results: list[CompareResult]
    ) -> None:
        """Store comparison results in the compare database.

        Args:
            compare_db_path: Path to the compare database.
            results: List of comparison results.
        """
        conn = duckdb.connect(str(compare_db_path))
        try:
            conn.execute("BEGIN TRANSACTION")
            try:
                conn.execute("DROP TABLE IF EXISTS compare_results")
                conn.execute(CREATE_COMPARE_RESULTS_SQL)
                for i, r in enumerate(results):
                    values = [i]
                    values.extend(
                        getattr(r, column) for column in COMPARE_RESULT_VALUE_COLUMNS
                    )
                    conn.execute(
                        INSERT_COMPARE_RESULTS_SQL,
                        values,
                    )
                conn.execute("COMMIT")
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    _logger.exception(
                        "Failed to roll back comparison result replacement"
                    )
                raise
        finally:
            conn.close()
