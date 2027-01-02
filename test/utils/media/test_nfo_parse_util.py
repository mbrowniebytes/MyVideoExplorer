from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock
from xml.etree import ElementTree as ET

import duckdb
import pytest

from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


class TestNfoParseUtil:
    @pytest.fixture
    def nfo_util(self):
        file_util = MagicMock(spec=FileUtil)
        return NfoParseUtil(file_util)

    def test_create_empty_movie_info(self, nfo_util):
        info = nfo_util.create_empty_movie_info()
        assert info["title"] == ""
        assert isinstance(info["genres"], list)
        assert isinstance(info["actors"], list)

    def test_parse_basic_fields(self, nfo_util):
        xml_data = """
        <movie>
            <title>Test Movie</title>
            <year>2024</year>
            <plot>Test plot.</plot>
        </movie>
        """
        root = ET.fromstring(xml_data)
        info = nfo_util.create_empty_movie_info()
        nfo_util._parse_basic_fields(root, info)
        assert info["title"] == "Test Movie"
        assert info["year"] == 2024
        assert info["plot"] == "Test plot."

    def test_parse_genres(self, nfo_util):
        xml_data = """
        <movie>
            <genre>Action</genre>
            <genre>Sci-Fi</genre>
        </movie>
        """
        root = ET.fromstring(xml_data)
        info = nfo_util.create_empty_movie_info()
        nfo_util._parse_genres(root, info)
        assert "Action" in info["genres"]
        assert "Sci-Fi" in info["genres"]

    def test_to_int(self, nfo_util):
        assert nfo_util._to_int("123") == 123
        assert nfo_util._to_int("abc") == 0
        assert nfo_util._to_int(None) == 0

    @pytest.mark.parametrize(
        ("width", "height", "expected"),
        [
            (1920, 1080, ("fhd", "bluray")),
            (720, 1280, ("sd", "dvd")),
            (1080, 1920, ("hd", "bluray")),
            (0, 0, ("tiny", "tiny")),
        ],
    )
    def test_video_labels_should_preserve_landscape_assumed_thresholds(
        self, nfo_util, width, height, expected
    ):
        assert nfo_util._video_labels(width, height) == expected

    def test_clean_text(self, nfo_util):
        assert nfo_util._clean_text("  hello  ") == "hello"
        assert nfo_util._clean_text(None) == ""

    def test_parse_nfo_should_be_safe_without_a_logger(self, tmp_path):
        nfo_util = NfoParseUtil(FileUtil(MagicMock()))

        assert nfo_util.parse_nfo() is None
        assert nfo_util.parse_nfo_file(str(tmp_path / "missing.nfo")) is None

    def test_parse_nfo_file_should_reject_internal_entities(self, tmp_path):
        nfo_path = tmp_path / "entity.nfo"
        nfo_path.write_text(
            '<!DOCTYPE movie [<!ENTITY title "Expanded title">]>'
            "<movie><title>&title;</title></movie>",
            encoding="utf-8",
        )
        nfo_util = NfoParseUtil(FileUtil(MagicMock()))

        assert nfo_util.parse_nfo_file(str(nfo_path)) is None


def test_parse_nfo_folder_should_refresh_changes_and_return_owned_data(tmp_path):
    folder = tmp_path / "movie"
    folder.mkdir()
    nfo_path = folder / "movie.nfo"
    file_util = FileUtil(MagicMock())
    nfo_util = NfoParseUtil(file_util)
    nfo_path.write_text("<movie><title>First</title></movie>", encoding="utf-8")

    first = nfo_util.parse_nfo_folder(str(folder))
    assert first is not None
    first["title"] = "Caller mutation"
    unchanged = nfo_util.parse_nfo_folder(str(folder))
    assert unchanged is not None
    assert unchanged["title"] == "First"

    nfo_path.write_text(
        "<movie><title>A changed title</title></movie>", encoding="utf-8"
    )
    changed = nfo_util.parse_nfo_folder(str(folder))
    assert changed is not None
    assert changed["title"] == "A changed title"

    nfo_path.unlink()
    assert nfo_util.parse_nfo_folder(str(folder)) is None
    nfo_path.write_text("<movie><title>Created</title></movie>", encoding="utf-8")
    created = nfo_util.parse_nfo_folder(str(folder))
    assert created is not None
    assert created["title"] == "Created"


def test_parse_nfo_folder_should_keep_shared_cache_results_isolated(tmp_path):
    folders = [tmp_path / "first", tmp_path / "second"]
    expected_titles = ["First Movie", "Second Movie"]
    for folder, title in zip(folders, expected_titles, strict=True):
        folder.mkdir()
        (folder / "movie.nfo").write_text(
            f"<movie><title>{title}</title></movie>", encoding="utf-8"
        )

    nfo_util = NfoParseUtil(FileUtil(MagicMock()))
    folders_to_parse = [str(folders[index % 2]) for index in range(20)]
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(nfo_util.parse_nfo_folder, folders_to_parse))

    titles = [result["title"] for result in results if result is not None]
    assert len(titles) == len(results)
    assert titles == [expected_titles[index % 2] for index in range(20)]


def test_nfo_metadata_should_expose_shared_scan_and_filter_fields(tmp_path):
    nfo_path = tmp_path / "movie.nfo"
    nfo_path.write_text(
        "<movie><mpaa>PG-13</mpaa><ratings><rating><value>8.2</value>"
        "</rating></ratings><director>First Director</director>"
        "<director>Second Director</director></movie>",
        encoding="utf-8",
    )
    nfo_util = NfoParseUtil(FileUtil(MagicMock()))

    movie_info = nfo_util.parse_nfo_file(str(nfo_path))

    assert movie_info is not None
    assert movie_info["rating"] == movie_info["score"] == "8.2"
    assert movie_info["mpaa"] == movie_info["rated"] == "PG-13"
    assert movie_info["directors"] == ["First Director", "Second Director"]
    assert movie_info["director"] == "First Director, Second Director"


def test_nfo_metadata_should_match_secondary_directors_in_filesystem_filters(
    tmp_path,
):
    folder = tmp_path / "movie"
    folder.mkdir()
    (folder / "movie.nfo").write_text(
        "<movie><director>First Director</director>"
        "<director>Second Director</director></movie>",
        encoding="utf-8",
    )
    nfo_util = NfoParseUtil(FileUtil(MagicMock()))
    filter_engine = FolderFilterEngine(nfo_util, MagicMock())
    folder_item = FileUtilModel(type="dir", name="movie", full_path=folder.as_posix())

    movie_info = filter_engine._get_movie_info(folder_item)

    assert movie_info is not None
    assert filter_engine._matches_nfo_filter("director", "Second Director", movie_info)


def test_nfo_metadata_should_save_scan_fields_and_all_directors(tmp_path):
    library = tmp_path / "library"
    folder = library / "movie"
    folder.mkdir(parents=True)
    video_path = folder / "movie.mkv"
    video_path.touch()
    (folder / "movie.nfo").write_text(
        "<movie><mpaa>PG-13</mpaa><ratings><rating><value>8.2</value>"
        "</rating></ratings><director>First Director</director>"
        "<director>Second Director</director></movie>",
        encoding="utf-8",
    )
    file_util = FileUtil(MagicMock())
    nfo_util = NfoParseUtil(file_util)
    movie_info = nfo_util.parse_nfo_folder(str(folder))
    assert movie_info is not None
    db_scan = DbScanUtil(str(tmp_path / "media.db"), file_util.path_utils)

    db_scan.save_media(
        [
            {
                "file_path": video_path.as_posix(),
                "type": "video",
                "metadata": movie_info,
            }
        ],
        library.as_posix(),
        require_files=True,
    )

    with duckdb.connect(db_scan.db_path) as connection:
        row = connection.execute(
            "SELECT score, rated, directors FROM media_file WHERE file_path = ?",
            [video_path.as_posix()],
        ).fetchone()

    assert row is not None
    assert float(row[0]) == 8.2
    assert row[1] == "PG-13"
    assert row[2] == ["First Director", "Second Director"]

    settings = MagicMock()
    settings.media_configs = [{"path": library.as_posix(), "label": "Library"}]
    settings.get_db_path.return_value = db_scan.db_path
    results = DbFilter(settings).filter(
        [{"filter": "director", "value": "Second Director"}]
    )

    assert [item.full_path for item in results] == [folder.as_posix()]
