from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import MagicMock

import duckdb
import pytest

from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.db.query_cancelled_error import QueryCancelledError
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


class TestFolderFilterEngine:
    @pytest.fixture
    def filter_instance(self):
        nfo_util = MagicMock(spec=NfoParseUtil)
        settings_state = MagicMock(spec=SettingsState)
        settings_state.db_enabled.return_value = False
        instance = FolderFilterEngine(nfo_util, settings_state)
        return instance

    def test_movie_info_query_error_should_not_retry_with_legacy_query(self, tmp_path):
        settings_state = MagicMock(spec=SettingsState)
        settings_state.db_enabled.return_value = True
        db_path = tmp_path / "media.db"
        db_path.touch()
        settings_state.media_configs = [{"path": tmp_path.as_posix()}]
        settings_state.get_db_path.return_value = db_path.as_posix()

        db_service = MagicMock()
        connection = MagicMock()
        db_service.connect.return_value.__enter__.return_value = connection
        legacy_result = MagicMock()
        legacy_result.fetchone.return_value = (
            None,
            None,
            None,
            None,
            None,
            None,
            [],
            [],
            [],
            [],
        )
        connection.execute.side_effect = [
            duckdb.CatalogException("schema drift"),
            legacy_result,
        ]
        filter_engine = FolderFilterEngine(
            MagicMock(spec=NfoParseUtil), settings_state, db_service=db_service
        )
        item = FileUtilModel(
            type="dir",
            name="Movie",
            full_path=(tmp_path / "movie").as_posix(),
            depth=0,
        )

        with pytest.raises(duckdb.Error, match="schema drift"):
            filter_engine._get_movie_info(item)

        assert connection.execute.call_count == 1

    def test_default_folders(self, filter_instance):
        """Verify that _default_folders returns only directories and dedupes them."""
        items = [
            FileUtilModel(type="dir", name="Dir1", full_path="/path/1", depth=0),
            FileUtilModel(type="dir", name="Dir1", full_path="/path/1", depth=0),
            FileUtilModel(type="file", name="File1", full_path="/path/f1", depth=0),
            FileUtilModel(type="dir", name="Dir2", full_path="/path/2", depth=0),
        ]
        result = filter_instance._default_folders(items)
        assert len(result) == 2
        assert result[0].name == "Dir1"
        assert result[1].name == "Dir2"

    def test_apply_filters_empty(self, filter_instance):
        """Verify apply_filters_requested returns default folders when no filters are provided."""
        items = [
            FileUtilModel(type="dir", name="Dir1", full_path="/path/1", depth=0),
            FileUtilModel(type="file", name="File1", full_path="/path/f1", depth=0),
        ]
        result = filter_instance.apply_filters(items, [])
        assert len(result) == 1
        assert result[0].name == "Dir1"

    def test_apply_filters_with_folder_match(self, filter_instance):
        """Verify filtering by folder name."""
        items = [
            FileUtilModel(
                type="dir", name="Movie Alpha", full_path="/path/alpha", depth=0
            ),
            FileUtilModel(
                type="dir", name="Series Beta", full_path="/path/beta", depth=0
            ),
        ]
        filters = [{"filter": "folder", "value": "Alpha"}]
        result = filter_instance.apply_filters(items, filters)
        assert len(result) == 1
        assert result[0].name == "Movie Alpha"

    def test_apply_filters_with_file_match(self, filter_instance):
        """Verify filtering by file name inside folder."""
        items = [
            FileUtilModel(type="dir", name="Folder1", full_path="/path/1", depth=0),
            FileUtilModel(
                type="file",
                name="video_match.mp4",
                full_path="/path/1/video_match.mp4",
                depth=1,
            ),
            FileUtilModel(type="dir", name="Folder2", full_path="/path/2", depth=0),
            FileUtilModel(
                type="file", name="other.mp4", full_path="/path/2/other.mp4", depth=1
            ),
        ]
        filters = [{"filter": "file", "value": "match"}]
        result = filter_instance.apply_filters(items, filters)
        assert len(result) == 1
        assert result[0].name == "Folder1"

    def test_apply_filters_with_nfo_genre_match(self, filter_instance):
        """Verify filtering by genre from NFO file."""
        items = [
            FileUtilModel(
                type="dir", name="Sci-Fi Movie", full_path="/path/scifi", depth=0
            ),
            FileUtilModel(
                type="file",
                name="movie.nfo",
                full_path="/path/scifi/movie.nfo",
                depth=1,
                file_type="nfo",
            ),
        ]
        filter_instance.nfo_parse_util.parse_nfo.return_value = {
            "genres": ["Action", "Sci-Fi"]
        }

        # Test with filter list - using lowercase for match
        filters = [{"filter": "genre", "value": "sci-fi"}]
        result = filter_instance.apply_filters(items, filters)
        assert len(result) == 1
        assert result[0].name == "Sci-Fi Movie"

    def test_item_matches_actor(self, filter_instance):
        """Verify the active matcher finds an actor from NFO metadata."""
        items = [
            FileUtilModel("dir", "Movie", "/path/movie", depth=0),
            FileUtilModel(
                "file", "movie.nfo", "/path/movie/movie.nfo", depth=1, file_type="nfo"
            ),
        ]
        filter_instance.nfo_parse_util.parse_nfo.return_value = {
            "actors": ["Tom Cruise", "Brad Pitt"]
        }

        results = filter_instance.apply_filters(
            items, [{"filter": "actor", "value": "cruise"}]
        )

        assert [item.full_path for item in results] == ["/path/movie"]

    def test_item_matches_director(self, filter_instance):
        """Verify the active matcher finds a director from NFO metadata."""
        items = [
            FileUtilModel("dir", "Movie", "/path/movie", depth=0),
            FileUtilModel(
                "file", "movie.nfo", "/path/movie/movie.nfo", depth=1, file_type="nfo"
            ),
        ]
        filter_instance.nfo_parse_util.parse_nfo.return_value = {
            "director": "Steven Spielberg"
        }

        results = filter_instance.apply_filters(
            items, [{"filter": "director", "value": "spielberg"}]
        )

        assert [item.full_path for item in results] == ["/path/movie"]

    def test_apply_filters_with_tag_match(self, filter_instance):
        """Verify filtering by tag."""
        items = [
            FileUtilModel(
                type="dir", name="Sci-Fi Movie", full_path="/path/scifi", depth=0
            ),
            FileUtilModel(
                type="file",
                name="movie.nfo",
                full_path="/path/scifi/movie.nfo",
                depth=1,
                file_type="nfo",
            ),
        ]
        filter_instance.nfo_parse_util.parse_nfo.return_value = {
            "tags": ["Favorite", "4K HDR"]
        }

        filters = [{"filter": "Tag", "value": "Favorite"}]
        result = filter_instance.apply_filters(items, filters)
        assert len(result) == 1
        assert result[0].name == "Sci-Fi Movie"

        # Multi-tag comma-separated filter value
        filters_multi = [{"filter": "Tag", "value": "Classic, 4K HDR"}]
        result_multi = filter_instance.apply_filters(items, filters_multi)
        assert len(result_multi) == 1
        assert result_multi[0].name == "Sci-Fi Movie"

        # Non-matching multi-tag filter
        filters_none = [{"filter": "Tag", "value": "Horror, Comedy"}]
        result_none = filter_instance.apply_filters(items, filters_none)
        assert len(result_none) == 0

        exact_tags = {
            "version": 1,
            "tags": ["Favorite", "4K HDR"],
            "match": "all_exact",
        }
        assert filter_instance._matches_tag(
            {"tags": ["Favorite", "4K HDR"]}, exact_tags
        )
        assert not filter_instance._matches_tag({"tags": ["Favorite"]}, exact_tags)
        assert filter_instance._matches_tag({"tags": ["Favorite"]}, "Favor")

    def test_apply_filters_title_match(self, filter_instance):
        """Verify the active matcher finds a title from NFO metadata."""
        items = [
            FileUtilModel("dir", "Movie", "/path/movie", depth=0),
            FileUtilModel(
                "file", "movie.nfo", "/path/movie/movie.nfo", depth=1, file_type="nfo"
            ),
        ]
        filter_instance.nfo_parse_util.parse_nfo.return_value = {
            "title": "Inception",
            "plot": "A thief who steals corporate secrets through dream-sharing technology",
        }

        matches = filter_instance.apply_filters(
            items, [{"filter": "title", "value": "Inception"}]
        )
        misses = filter_instance.apply_filters(
            items, [{"filter": "title", "value": "Avatar"}]
        )

        assert [item.full_path for item in matches] == ["/path/movie"]
        assert misses == []

    def test_apply_filters_dirs_first_hierarchy(self, filter_instance):
        """Verify filtering when all directory items precede all file items in input list."""
        items = [
            FileUtilModel(
                type="dir",
                name="The Matrix (1999)",
                full_path="/movies/matrix",
                depth=1,
            ),
            FileUtilModel(
                type="dir", name="Titanic (1997)", full_path="/movies/titanic", depth=1
            ),
            FileUtilModel(
                type="file",
                name="matrix.mkv",
                full_path="/movies/matrix/matrix.mkv",
                depth=2,
                file_type="video",
            ),
            FileUtilModel(
                type="file",
                name="movie.nfo",
                full_path="/movies/matrix/movie.nfo",
                depth=2,
                file_type="nfo",
            ),
            FileUtilModel(
                type="file",
                name="titanic.mkv",
                full_path="/movies/titanic/titanic.mkv",
                depth=2,
                file_type="video",
            ),
            FileUtilModel(
                type="file",
                name="movie.nfo",
                full_path="/movies/titanic/movie.nfo",
                depth=2,
                file_type="nfo",
            ),
        ]

        def parse_nfo_mock(nfo_file):
            if "matrix" in nfo_file:
                return {
                    "title": "The Matrix",
                    "genres": ["Action", "Sci-Fi"],
                    "tags": ["Cyberpunk", "Favorite"],
                }
            return {
                "title": "Titanic",
                "genres": ["Drama", "Romance"],
                "tags": ["Classic"],
            }

        filter_instance.nfo_parse_util.parse_nfo.side_effect = parse_nfo_mock

        # Filter by Sci-Fi genre: only Matrix should match
        result = filter_instance.apply_filters(
            items, [{"filter": "Genre", "value": "Sci-Fi"}]
        )
        assert len(result) == 1
        assert result[0].name == "The Matrix (1999)"
        assert result[0].full_path == "/movies/matrix"

        # Filter by Drama genre: only Titanic should match
        result = filter_instance.apply_filters(
            items, [{"filter": "Genre", "value": "Drama"}]
        )
        assert len(result) == 1
        assert result[0].name == "Titanic (1997)"
        assert result[0].full_path == "/movies/titanic"

        # Combined filter: Folder 'Matrix' AND Genre 'Action'
        result = filter_instance.apply_filters(
            items,
            [
                {"filter": "Folder", "value": "Matrix"},
                {"filter": "Genre", "value": "Action"},
            ],
        )
        assert len(result) == 1
        assert result[0].name == "The Matrix (1999)"

        # Combined filter: Folder 'Titanic' AND Genre 'Sci-Fi' -> no match
        result = filter_instance.apply_filters(
            items,
            [
                {"filter": "Folder", "value": "Titanic"},
                {"filter": "Genre", "value": "Sci-Fi"},
            ],
        )
        assert len(result) == 0

    def test_apply_filters_nfo_filter(self, filter_instance):
        """Verify filtering with generic NFO filter type."""
        items = [
            FileUtilModel(type="dir", name="Movie 1", full_path="/movies/m1", depth=1),
            FileUtilModel(
                type="file",
                name="movie.nfo",
                full_path="/movies/m1/movie.nfo",
                depth=2,
                file_type="nfo",
            ),
        ]
        filter_instance.nfo_parse_util.parse_nfo.return_value = {
            "title": "Interstellar",
            "plot": "A team of explorers travel through a wormhole in space",
            "director": "Christopher Nolan",
            "actors": ["Matthew McConaughey"],
            "genres": ["Sci-Fi", "Adventure"],
            "tags": ["Space"],
        }

        assert (
            len(
                filter_instance.apply_filters(
                    items, [{"filter": "NFO", "value": "wormhole"}]
                )
            )
            == 1
        )
        assert (
            len(
                filter_instance.apply_filters(
                    items, [{"filter": "NFO", "value": "McConaughey"}]
                )
            )
            == 1
        )
        assert (
            len(
                filter_instance.apply_filters(
                    items, [{"filter": "NFO", "value": "Nolan"}]
                )
            )
            == 1
        )
        assert (
            len(
                filter_instance.apply_filters(
                    items, [{"filter": "NFO", "value": "Nonexistent"}]
                )
            )
            == 0
        )

    def test_apply_filters_cancelled_during_nfo_read_should_skip_later_files(
        self, filter_instance
    ):
        items = [
            FileUtilModel("dir", "First", "/movies/first", depth=0),
            FileUtilModel(
                "file",
                "first.nfo",
                "/movies/first/first.nfo",
                depth=1,
                file_type="nfo",
            ),
            FileUtilModel("dir", "Second", "/movies/second", depth=0),
            FileUtilModel(
                "file",
                "second.nfo",
                "/movies/second/second.nfo",
                depth=1,
                file_type="nfo",
            ),
        ]
        first_nfo_started = Event()
        release_first_nfo = Event()
        parsed_paths: list[str] = []

        def parse_nfo(nfo_file: str) -> dict:
            parsed_paths.append(nfo_file)
            if len(parsed_paths) == 1:
                first_nfo_started.set()
                assert release_first_nfo.wait(timeout=2)
            return {}

        filter_instance.nfo_parse_util.parse_nfo.side_effect = parse_nfo
        cancellation = QueryCancellation()

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                filter_instance.apply_filters,
                items,
                [{"filter": "Genre", "value": "Drama"}],
                cancellation=cancellation,
            )
            try:
                assert first_nfo_started.wait(timeout=2)
                cancellation.cancel()
            finally:
                release_first_nfo.set()

            with pytest.raises(QueryCancelledError):
                future.result(timeout=2)

        assert parsed_paths == ["/movies/first/first.nfo"]
