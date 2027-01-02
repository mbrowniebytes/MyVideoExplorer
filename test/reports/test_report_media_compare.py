from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import pytest

from MyVideoExplorer.compare.compare_format import COMPARE_COLUMNS
from MyVideoExplorer.compare.compare_result_schema import (
    COMPARE_RESULT_COLUMNS,
    CREATE_COMPARE_RESULTS_SQL,
    INSERT_COMPARE_RESULTS_SQL,
)
from MyVideoExplorer.reports import report_media_compare as report_module
from MyVideoExplorer.reports.report_media_compare import write_media_compare_report


@pytest.fixture
def compare_db(tmp_path: Path) -> Path:
    database_path = tmp_path / "compare.duckdb"
    connection = duckdb.connect(str(database_path))
    connection.execute(CREATE_COMPARE_RESULTS_SQL)
    connection.close()
    return database_path


def _insert_comparison(
    connection: duckdb.DuckDBPyConnection,
    row_id: int,
    status: str,
    *,
    local_present: bool = True,
    compare_present: bool = True,
    local_title: str = "Local title",
    compare_title: str = "Compare title",
) -> None:
    values = dict.fromkeys(COMPARE_RESULT_COLUMNS)
    values.update(
        {
            "row_id": row_id,
            "status": status,
            "match_score": 82,
            "confidence": 0.9,
        }
    )
    if local_present:
        values.update(
            {
                "local_file_path": f"/local/{row_id}.mkv",
                "local_title": local_title,
                "local_width": 1920,
                "local_height": 1080,
                "local_codec": "h264",
                "local_bitrate": 12_000_000,
                "local_audio_channels": 6,
                "local_audio_bitrate": 600_000,
                "local_has_subtitles": False,
                "local_file_size": 2_147_483_648,
            }
        )
    if compare_present:
        values.update(
            {
                "compare_file_path": f"/compare/{row_id}.mp4",
                "compare_title": compare_title,
                "compare_width": 1920,
                "compare_height": 1080,
                "compare_codec": "h264",
                "compare_bitrate": 12_000_000,
                "compare_audio_channels": 6,
                "compare_audio_bitrate": 600_000,
                "compare_has_subtitles": True,
                "compare_file_size": 2_147_483_648,
            }
        )
    connection.execute(
        INSERT_COMPARE_RESULTS_SQL,
        [values[column] for column in COMPARE_RESULT_COLUMNS],
    )


def _read_csv(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as report_file:
        return list(csv.reader(report_file))


def test_report_writes_all_statuses_grouped_by_status(compare_db: Path, tmp_path: Path):
    connection = duckdb.connect(str(compare_db))
    _insert_comparison(connection, 9, "similar", local_title="Later local")
    _insert_comparison(connection, 1, "match")
    _insert_comparison(
        connection,
        4,
        "missing",
        local_present=False,
        compare_title="Compare only",
    )
    _insert_comparison(connection, 3, "similar", local_title="Earlier local")
    connection.close()
    report_path = tmp_path / "report.csv"

    assert write_media_compare_report(compare_db, report_path) == report_path

    rows = _read_csv(report_path)
    assert rows[0] == [column["title"] for column in COMPARE_COLUMNS]
    assert rows[1:] == [
        [
            "1L",
            "Local title",
            "2.00 GB",
            "match",
            "82",
            "1920x1080",
            "h264",
            "12.0 Mbps",
            "6 @ 0.6Mbps",
            "",
            ".mkv",
        ],
        [
            "1C",
            "Compare title",
            "2.00 GB",
            "match",
            "82",
            "1920x1080",
            "h264",
            "12.0 Mbps",
            "6 @ 0.6Mbps",
            "Yes",
            ".mp4",
        ],
        ["2L", "", "", "missing", "82", "", "", "", "", "", ""],
        [
            "2C",
            "Compare only",
            "2.00 GB",
            "missing",
            "82",
            "1920x1080",
            "h264",
            "12.0 Mbps",
            "6 @ 0.6Mbps",
            "Yes",
            ".mp4",
        ],
        [
            "3L",
            "Earlier local",
            "2.00 GB",
            "similar",
            "78",
            "1920x1080",
            "h264",
            "12.0 Mbps",
            "6 @ 0.6Mbps",
            "",
            ".mkv",
        ],
        [
            "3C",
            "Compare title",
            "2.00 GB",
            "similar",
            "86",
            "1920x1080",
            "h264",
            "12.0 Mbps",
            "6 @ 0.6Mbps",
            "Yes",
            ".mp4",
        ],
        [
            "4L",
            "Later local",
            "2.00 GB",
            "similar",
            "78",
            "1920x1080",
            "h264",
            "12.0 Mbps",
            "6 @ 0.6Mbps",
            "",
            ".mkv",
        ],
        [
            "4C",
            "Compare title",
            "2.00 GB",
            "similar",
            "86",
            "1920x1080",
            "h264",
            "12.0 Mbps",
            "6 @ 0.6Mbps",
            "Yes",
            ".mp4",
        ],
    ]


@pytest.mark.parametrize("title", ["=1+1", " \t-1+2", "\x00@SUM(1,1)", "\u200b+1"])
def test_report_neutralizes_formula_leading_titles(
    compare_db: Path, tmp_path: Path, title: str
):
    connection = duckdb.connect(str(compare_db))
    _insert_comparison(connection, 1, "match", local_title=title, compare_title=title)
    connection.close()
    report_path = tmp_path / "report.csv"

    write_media_compare_report(compare_db, report_path)

    rows = _read_csv(report_path)
    assert rows[1][1] == f"'{title}"
    assert rows[2][1] == f"'{title}"


def test_empty_report_contains_headers_only(compare_db: Path, tmp_path: Path):
    report_path = tmp_path / "empty.csv"

    write_media_compare_report(compare_db, report_path)

    assert _read_csv(report_path) == [[column["title"] for column in COMPARE_COLUMNS]]


def test_failed_report_does_not_create_destination(tmp_path: Path):
    database_path = tmp_path / "invalid.duckdb"
    connection = duckdb.connect(str(database_path))
    connection.close()
    report_path = tmp_path / "report.csv"

    with pytest.raises(duckdb.CatalogException):
        write_media_compare_report(database_path, report_path)

    assert not report_path.exists()


def test_report_reader_should_use_repository_batches(
    compare_db: Path, tmp_path: Path, monkeypatch
):
    connection = duckdb.connect(str(compare_db))
    _insert_comparison(connection, 1, "match")
    connection.close()
    requested_batches: list[int] = []

    class FakeRepository:
        def __init__(self, database_path: Path):
            assert database_path == compare_db

        def iter_batches(self, batch_size: int):
            requested_batches.append(batch_size)
            yield []

    monkeypatch.setattr(
        report_module,
        "CompareReportRepository",
        FakeRepository,
    )
    report_path = tmp_path / "repository-report.csv"

    write_media_compare_report(compare_db, report_path)

    assert requested_batches
