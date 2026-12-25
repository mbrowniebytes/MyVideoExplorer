from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import duckdb
import pytest
from PySide6.QtGui import QImage

from test.performance.generate_dataset import generate_dataset


def test_generate_dataset_creates_matching_media_rows_and_files(tmp_path: Path):
    output, database_path, media_dir = generate_dataset(tmp_path / "dataset", count=3)

    with duckdb.connect(str(database_path), read_only=True) as connection:
        rows = connection.execute(
            "SELECT file_path FROM media_file ORDER BY file_path"
        ).fetchall()
        stats = connection.execute(
            "SELECT files_count, images_count, videos_count, nfo_count "
            "FROM media_path_stats"
        ).fetchone()

    movie_dirs = sorted(media_dir.iterdir())
    assert output.is_dir()
    assert len(rows) == 3
    assert len(movie_dirs) == 3
    assert stats == (9, 3, 3, 3)
    for row, movie_dir in zip(rows, movie_dirs, strict=True):
        assert Path(row[0]).as_posix() == (movie_dir / "movie.mp4").as_posix()
        assert (movie_dir / "movie.mp4").is_file()
        nfo = ET.parse(movie_dir / "movie.nfo").getroot()
        assert nfo.findtext("title") == movie_dir.name.replace(
            "movie-", "Performance Movie "
        )
        poster = QImage(str(movie_dir / "poster.jpg"))
        assert not poster.isNull()
        assert poster.width() == 1
        assert poster.height() == 1


def test_generate_dataset_replaces_only_owned_generated_content(tmp_path: Path):
    output_path = tmp_path / "dataset"
    output, database_path, media_dir = generate_dataset(output_path, count=3)
    retained_file = output / "keep.txt"
    retained_file.write_text("unrelated", encoding="utf-8")

    generate_dataset(output_path, count=1, replace_existing=True)

    with duckdb.connect(str(database_path), read_only=True) as connection:
        result = connection.execute("SELECT count(*) FROM media_file").fetchone()
    assert result is not None
    row_count = result[0]

    assert row_count == 1
    assert len(list(media_dir.iterdir())) == 1
    assert retained_file.read_text(encoding="utf-8") == "unrelated"


def test_generate_dataset_refuses_to_replace_unowned_output(tmp_path: Path):
    output_path = tmp_path / "dataset"
    output_path.mkdir()
    retained_file = output_path / "keep.txt"
    retained_file.write_text("unrelated", encoding="utf-8")

    with pytest.raises(FileExistsError, match="unrecognized"):
        generate_dataset(output_path, count=1, replace_existing=True)

    assert retained_file.read_text(encoding="utf-8") == "unrelated"
