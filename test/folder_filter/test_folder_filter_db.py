from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


class TestFolderNavFiltersDB:
    @pytest.fixture
    def settings_mock(self, tmp_path):
        settings = MagicMock()
        # Mock media_configs with absolute paths or paths that will match
        settings.settings_data_model.media_configs = [
            {"label": "Movies", "path": "movies"},
        ]
        settings.settings_data_model.db_enabled.return_value = True

        # Mock get_db_path to return a path that exists
        # We'll create a dummy db file
        db_path = tmp_path / "Test.db"
        db_path.write_text("dummy", encoding="utf-8")

        settings.settings_data_model.get_db_path.return_value = db_path

        settings.saved_filters = []
        return settings

    @pytest.fixture
    def nav_filters(self, qtbot, settings_mock):
        file_util = MagicMock(spec=FileUtil)

        # Mock build_hierarchy_from_paths with a nested subfolder structure
        def build_hierarchy_mock(paths, folder_path):
            models = []
            for p in [
                "movies",
                "movies/subdir1",
                "movies/subdir1/movie1.mp4",
                "movies/subdir1/movie2.mp4",
            ]:
                m = MagicMock(spec=FileUtilModel)
                m.full_path = p
                m.is_dir = p in ("movies", "movies/subdir1")
                m.is_file = not m.is_dir
                m.name = p.rsplit("/", maxsplit=1)[-1]
                models.append(m)
            return models

        file_util.build_hierarchy_from_paths = build_hierarchy_mock

        nfo_util = MagicMock(spec=NfoParseUtil)
        # We need to ensure FolderFilterEngine also uses the updated db_enabled status
        engine = FolderFilterEngine(nfo_util, settings_mock.settings_data_model)

        mock_log = MagicMock()
        widget = FolderFilters(engine, file_util, settings_mock, mock_log, LangEn())
        widget.root_folders = ["movies"]  # Matches config path
        widget.build()
        qtbot.addWidget(widget)
        return widget

    def test_apply_filters_db_enabled(self, nav_filters, qtbot, tmp_path):
        """DB filter uses the configured database and resolves nested matches to parent folders."""
        with patch.object(nav_filters.db_filter.db_service, "open") as mock_open:
            mock_con = MagicMock()
            mock_open.return_value = mock_con
            # Mock the query result with nested subfolder matches
            mock_con.execute.return_value.fetchall.return_value = [
                ("movies/subdir1/movie1.mp4",),
                ("movies/subdir1/movie2.mp4",),
            ]

            # Add a filter to ensure we get results back
            nav_filters.filter_table.add_filter("File", "movie")

            on_complete_mock = MagicMock()

            nav_filters.apply_filters(
                selected_folders=["movies"], on_complete=on_complete_mock
            )
            qtbot.waitUntil(lambda: on_complete_mock.called)

            mock_open.assert_called_with((tmp_path / "Test.db").as_posix())

            items = on_complete_mock.call_args[0][0]
            # Nested matches resolve to their parent directory
            assert [item.full_path for item in items] == ["movies/subdir1"]
            assert items[0].is_dir
