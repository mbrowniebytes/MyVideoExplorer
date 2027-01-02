from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pytest

from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.utils.filesystem.file_util import FileUtil


def get_year(db_path: str, file_path: str) -> int | None:
    with duckdb.connect(Path(db_path).as_posix()) as con:
        result = con.execute(
            "SELECT year FROM media_file WHERE file_path = ?",
            (Path(file_path).as_posix(),),
        ).fetchone()
    return result[0] if result else None


@pytest.fixture(scope="module")
def scan_workspace(tmp_path_factory):
    """Shared workspace for every year-resolution case."""
    return tmp_path_factory.mktemp("year_validation")


@pytest.mark.parametrize(
    ("root_name", "entries", "expected"),
    [
        # Empty metadata year with no year in the filename stays NULL.
        (
            "case_empty_year",
            [("video1.mp4", {"title": "Movie 1", "year": ""})],
            [("video1.mp4", None)],
        ),
        # Missing/empty years fall back to the filename pattern.
        (
            "case_filename_fallback",
            [
                ("The Matrix (1999).mp4", {"title": "The Matrix", "year": 0}),
                ("Inception.2010.1080p.mkv", {"title": "Inception", "year": ""}),
            ],
            [("The Matrix (1999).mp4", 1999), ("Inception.2010.1080p.mkv", 2010)],
        ),
        # With no metadata at all, the year comes from the root folder name.
        (
            "case_folder_fallback/Interstellar (2014)",
            [("movie.mkv", None)],
            [("movie.mkv", 2014)],
        ),
        # Metadata year wins over filename and parent folder years.
        (
            "case_nfo_precedence/Film (2014)",
            [("Film (1999).mkv", {"year": "2001"})],
            [("Film (1999).mkv", 2001)],
        ),
    ],
)
def test_year_validation_should_apply_metadata_fallback_rules(
    scan_workspace, root_name, entries, expected
):
    db_path = str(scan_workspace / "years.db")
    db_util = DbScanUtil(db_path)
    root = str(scan_workspace / root_name)

    db_util.save_media(
        [
            {"file_path": str(Path(root) / file_name), "metadata": metadata}
            for file_name, metadata in entries
        ],
        root,
    )

    for file_name, expected_year in expected:
        assert get_year(db_path, str(Path(root) / file_name)) == expected_year


def test_year_fallback_range_and_filename_precedence(tmp_path):
    current_year = dt.datetime.now(dt.UTC).year
    accepted_future = current_year + 10
    rejected_future = current_year + 11

    assert FileUtil.extract_year_from_path("Movie.1900.mkv") == 1900
    assert (
        FileUtil.extract_year_from_path(f"Movie ({accepted_future}).mkv")
        == accepted_future
    )
    assert FileUtil.extract_year_from_path(f"Movie ({rejected_future}).mkv") is None
    assert FileUtil.extract_year_from_path("Movie (1899).mkv") is None
    assert FileUtil.extract_year_from_path("Movie.1080p.2160p.mkv") is None
    assert (
        FileUtil.extract_year_from_path(
            str(tmp_path / "Folder (2014)" / "Film (1999).mkv")
        )
        == 1999
    )


def test_scan_normalizes_windows_paths_to_posix(tmp_path):
    db_path = str(tmp_path / "posix_paths.db")
    db_util = DbScanUtil(db_path)
    windows_path = r"C:\Media\Film (2020)\movie.mkv"

    db_util.save_media(
        [{"file_path": windows_path, "metadata": {"year": 2020}}],
        r"C:\Media\Film (2020)",
    )

    with duckdb.connect(Path(db_path).as_posix()) as con:
        row = con.execute("SELECT file_path, media_path FROM media_file").fetchone()
        assert row is not None
        file_path, media_path = row
    assert file_path == "C:/Media/Film (2020)/movie.mkv"
    assert media_path == "C:/Media/Film (2020)"
