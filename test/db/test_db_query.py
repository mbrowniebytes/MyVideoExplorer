from __future__ import annotations

import duckdb

from MyVideoExplorer.db.db_query import DbQuery
from MyVideoExplorer.utils.filesystem.file_util_type import FileUtilType


def test_select_video_files_matches_extensions_with_leading_dot(tmp_path):
    db_path = str(tmp_path / "media.db")
    with duckdb.connect(db_path) as con:
        con.execute("CREATE TABLE media_file (id BIGINT, file_path VARCHAR)")
        con.executemany(
            "INSERT INTO media_file VALUES (?, ?)",
            [
                (1, "D:/Movies/movie.mp4"),
                (2, "D:/Movies/movie.MKV"),
                (3, "D:/Movies/notes.txt"),
                (4, "D:/Movies/movie"),
            ],
        )

        rows = con.execute(
            DbQuery.MediaFile.SELECT_VIDEO_FILES,
            (list(FileUtilType.VIDEO_EXTS),),
        ).fetchall()

    assert rows == [(1, "D:/Movies/movie.mp4"), (2, "D:/Movies/movie.MKV")]
