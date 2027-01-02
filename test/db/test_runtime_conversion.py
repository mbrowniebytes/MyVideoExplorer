from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from MyVideoExplorer.db.db_scan import DbScanUtil


@pytest.mark.parametrize(
    ("runtime", "expected_seconds"),
    [
        ("", 0),
        ("10", 600),  # 10 minutes * 60 = 600 seconds
    ],
)
def test_runtime_conversion_should_store_seconds(tmp_path, runtime, expected_seconds):
    db_path = str(tmp_path / "test.db")
    db_util = DbScanUtil(db_path)
    folder_path = str(tmp_path / "test_folder")

    file1 = str(Path(folder_path) / "video1.mp4")

    db_util.save_media(
        [
            {
                "file_path": file1,
                "dir": folder_path,
                "metadata": {"title": "Movie 1", "runtime": runtime},
            }
        ],
        folder_path,
    )

    with duckdb.connect(db_path) as con:
        row = con.execute(
            "SELECT runtime FROM media_file WHERE file_path = ?",
            (Path(file1).as_posix(),),
        ).fetchone()
    assert row is not None
    assert row[0] == expected_seconds
