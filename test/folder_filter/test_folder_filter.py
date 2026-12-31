from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Event
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import ANY, MagicMock

import duckdb
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QComboBox, QLabel, QToolButton

from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.db.filters.db_filter_worker import (
    DbFilterWorker,
    retain_db_filter_worker,
)
from MyVideoExplorer.db.filters.db_filters import DbFilters
from MyVideoExplorer.folder_filter.filter_criteria_dialog import FilterCriteriaDialog
from MyVideoExplorer.folder_filter.filter_tag_value_widget import FilterTagValueWidget
from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.folder_filter.folder_filter_table import FolderFilterTable
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.filters.settings_filter_tab import SettingsFilterTab
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filtering.filter_criteria_validation_error import (
    FilterCriteriaValidationError,
)
from MyVideoExplorer.utils.filtering.filter_criteria_value import (
    encode_tag_filter_value,
)
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


class TestFolderNavFilters:
    def test_saved_filter_live_sort_sets_folder_navigation_order(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.saved_filters = [
            {"name": "Newest first", "filters": [], "sort_option": "z_a"}
        ]
        nav_filters._refresh_saved_filters_combo()
        sort_labels: list[str] = []
        nav_filters.filter_sort_label_changed.connect(sort_labels.append)
        nav_filters.saved_filters_combo.setCurrentIndex(
            nav_filters.saved_filters_combo.findData("Newest first")
        )
        nav_filters.db_filter.matching_videos = MagicMock(
            return_value=[
                {"file_path": "/movies/Zulu/movie.mkv"},
                {"file_path": "/movies/Alpha/movie.mkv"},
            ]
        )
        nav_filters.folder_sort_option = "filter_sort"
        folders = [
            FileUtilModel(type="dir", name="Alpha", full_path="/movies/Alpha", depth=0),
            FileUtilModel(type="dir", name="Zulu", full_path="/movies/Zulu", depth=0),
        ]

        nav_filters._apply_saved_filter_sort(folders, [])

        assert sort_labels[-1] == "Z-A"
        assert [folder.sort_index for folder in folders] == [1, 0]

    def test_saved_filter_folder_sort_should_assign_earliest_rank_to_ancestors(
        self, nav_filters, caplog
    ):
        nav_filters.db_filter.matching_videos = MagicMock(
            return_value=[
                {"file_path": "/movies/Zulu/Other/first.mkv"},
                {"file_path": "/movies/Alpha/movie.mkv"},
                {"file_path": "/movies/Zulu/Nested/first.mkv"},
                {"file_path": "/movies/Zulu/Nested/second.mkv"},
            ]
        )
        folders = [
            FileUtilModel("dir", "Nested", "/movies/Zulu/Nested", depth=1),
            FileUtilModel("dir", "Zulu", "/movies/Zulu"),
            FileUtilModel("dir", "Alpha", "/movies/Alpha"),
            FileUtilModel("dir", "Empty", "/movies/Empty"),
        ]

        with caplog.at_level(
            logging.DEBUG,
            logger="MyVideoExplorer.folder_filter.folder_filter",
        ):
            nav_filters._apply_saved_filter_sort(
                folders, [], (True, "filter_sort", "Saved", "z_a")
            )

        assert [folder.sort_index for folder in folders] == [2, 0, 1, None]
        assert (
            "FolderFilters saved-filter folder ranking: videos=4 folders=4 "
            "ranked_folders=3" in caplog.text
        )
        assert "elapsed_ms=" in caplog.text

    def test_explicit_folder_sort_should_override_saved_filter_sort(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.saved_filters = [
            {"name": "Newest first", "filters": [], "sort_option": "z_a"}
        ]
        nav_filters._refresh_saved_filters_combo()
        nav_filters.saved_filters_combo.setCurrentIndex(
            nav_filters.saved_filters_combo.findData("Newest first")
        )
        nav_filters.folder_sort_option = "last_played"
        nav_filters.db_filter.matching_videos = MagicMock(
            return_value=[{"file_path": "/movies/Alpha/movie.mkv"}]
        )

        nav_filters._apply_saved_filter_sort(
            [
                FileUtilModel(
                    type="dir", name="Alpha", full_path="/movies/Alpha", depth=0
                )
            ],
            [],
        )

        nav_filters.db_filter.matching_videos.assert_called_once_with(
            [], sort_option="last_played"
        )

    def test_db_disabled_alphabetical_sort_should_order_nested_folders(
        self, nav_filters
    ):
        nav_filters.db_filter.matching_videos = MagicMock(
            side_effect=AssertionError("database sort must not be queried")
        )
        folders = [
            FileUtilModel("dir", "Zulu", "/movies/Zulu"),
            FileUtilModel("dir", "Nested", "/movies/Zulu/Nested", depth=1),
            FileUtilModel("dir", "Alpha", "/movies/Alpha"),
        ]

        nav_filters._apply_saved_filter_sort(
            folders, [], (False, "filter_sort", "Alphabetical", "a_z")
        )

        assert [
            folder.name
            for folder in sorted(
                folders,
                key=lambda folder: cast(int, folder.sort_index),
            )
        ] == [
            "Alpha",
            "Nested",
            "Zulu",
        ]
        nav_filters.db_filter.matching_videos.assert_not_called()

    @pytest.mark.parametrize("sort_option", ["last_played", "qty_played", "manual"])
    def test_db_disabled_metadata_sort_should_fall_back_to_path_order(
        self, nav_filters, sort_option
    ):
        nav_filters.db_filter.matching_videos = MagicMock(
            side_effect=AssertionError("database sort must not be queried")
        )
        folders = [
            FileUtilModel("dir", "Zulu", "/movies/Zulu", sort_index=0),
            FileUtilModel("dir", "Alpha", "/movies/Alpha", sort_index=1),
        ]

        nav_filters._apply_saved_filter_sort(
            folders, [], (False, "filter_sort", "Unavailable", sort_option)
        )

        assert [folder.sort_index for folder in folders] == [None, None]
        nav_filters.db_filter.matching_videos.assert_not_called()
        nav_filters.log_util.warning.assert_called_once()

    def test_play_history_query_preserves_metadata_field_count(
        self, monkeypatch, tmp_path
    ):
        state = MagicMock()
        state.db_enabled.return_value = True
        state.media_configs = [{"path": str(tmp_path)}]
        state.get_db_path.return_value = str(tmp_path / "media.duckdb")
        (tmp_path / "media.duckdb").touch()
        connection = MagicMock()
        connection.execute.return_value.fetchone.return_value = (
            "Title",
            2001,
            "Plot",
            None,
            None,
            None,
            [],
            [],
            [],
            [],
            7,
            date(2024, 1, 2),
        )
        monkeypatch.setattr(
            "MyVideoExplorer.folder_filter.folder_filter_engine.duckdb.connect",
            lambda _path: connection,
        )
        engine = FolderFilterEngine(MagicMock(), state)
        item = FileUtilModel(
            type="file",
            name="movie.mkv",
            full_path=str(tmp_path / "movie.mkv"),
        )

        movie_info = engine._get_movie_info(item)

        assert movie_info is not None
        assert movie_info["title"] == "Title"
        assert movie_info["qty_played"] == 7
        assert movie_info["last_played"] == date(2024, 1, 2)

    def test_saved_filter_query_supports_search_comparison_operators(self):
        db_filter = DbFilter(MagicMock())

        sql, parameters = db_filter.build_query(
            [
                {"filter": "Year", "value": "custom|>=|2000"},
                {"filter": "Qty Played", "value": "custom|!=|3"},
                {
                    "filter": "Last Played",
                    "value": "custom|<=|2024-01-02",
                },
            ]
        )

        assert "year >= ?" in sql
        assert "coalesce(qty_played, 0) != ?" in sql
        assert "last_played <= ?" in sql
        assert parameters == [2000, 3, date(2024, 1, 2)]

    def test_comparison_filters_round_trip_through_filter_table(self, qtbot):
        table = FolderFilterTable([], [], readonly=False)
        qtbot.addWidget(table)
        expected = [
            {"filter": "Year", "value": "custom|>=|2000"},
            {"filter": "Qty Played", "value": "custom|!=|3"},
            {"filter": "Last Played", "value": "custom|<=|2024-01-02"},
        ]

        for filter_item in expected:
            table.add_filter(filter_item["filter"], filter_item["value"])

        assert table.collect_filters() == expected

    @pytest.mark.parametrize(
        ("filter_type", "value"),
        [
            ("Qty Played", "custom|~|bad"),
            ("Last Played", "custom|>|not-a-date"),
            ("Tag", {"version": 2, "tags": ["Drama"]}),
        ],
    )
    def test_invalid_filter_value_should_round_trip_without_normalizing(
        self, qtbot, filter_type, value
    ):
        table = FolderFilterTable([], [], readonly=False)
        qtbot.addWidget(table)
        table.add_filter(filter_type, value)

        assert table.collect_filters() == [{"filter": filter_type, "value": value}]

    def test_invalid_filter_should_block_dialog_save(self, qtbot):
        dialog = FilterCriteriaDialog(
            genres=[],
            media_configs=[],
            filter_name="Broken",
            filters=[{"filter": "Qty Played", "value": "not-a-quantity"}],
        )
        qtbot.addWidget(dialog)
        saved = QSignalSpy(dialog.saved)

        dialog._on_save()

        assert saved.count() == 0
        assert dialog._results_error_label is not None
        assert "invalid value" in dialog._results_error_label.text().casefold()

    def test_invalid_filter_should_not_start_folder_scan(self, nav_filters):
        errors: list[str] = []
        nav_filters.scan_failed.connect(errors.append)
        nav_filters.file_util.get_files_from_path_async = MagicMock()
        nav_filters.filter_table.add_filter("Unknown", "value")

        nav_filters.apply_filters()

        assert len(errors) == 1
        assert "unsupported filter type" in errors[0].casefold()
        nav_filters.file_util.get_files_from_path_async.assert_not_called()

    def test_filter_result_processing_failure_should_emit_scan_error(
        self, nav_filters, qtbot
    ):
        nav_filters.settings.settings_data_model.db_enabled.return_value = False
        nav_filters.filter_table.collect_filters = MagicMock(return_value=[])
        nav_filters.collect_media_filters = MagicMock(return_value=[])
        nav_filters._apply_filters_internal = MagicMock(
            side_effect=RuntimeError("result processing failed")
        )
        nav_filters.file_util.get_files_from_path_async.side_effect = (
            lambda _path, on_complete, **_kwargs: on_complete([])
        )
        with qtbot.waitSignal(nav_filters.scan_failed) as failure:
            nav_filters.apply_filters(on_complete=lambda _items: None)

        assert failure.args == ["result processing failed"]

    def test_local_filter_engine_invalid_criteria_should_be_rejected(self):
        engine = FolderFilterEngine(MagicMock(), MagicMock())
        items = [FileUtilModel("dir", "Movie", "/media/Movie")]

        with pytest.raises(FilterCriteriaValidationError):
            engine.apply_filters(items, [{"filter": "unsupported", "value": "text"}])

    def test_exact_tag_mode_should_survive_saved_filter_table_edits(self, qtbot):
        table = FolderFilterTable([], [], readonly=False)
        qtbot.addWidget(table)
        exact_value = {
            "version": 1,
            "tags": ["Drama"],
            "match": "all_exact",
        }
        table.add_filter("Tag", exact_value)
        tag_widget = table.cellWidget(0, 1)
        assert isinstance(tag_widget, FilterTagValueWidget)
        tag_widget.add_tag("Comedy", emit_signal=False)

        assert table.collect_filters() == [
            {
                "filter": "Tag",
                "value": {
                    "version": 1,
                    "tags": ["Drama", "Comedy"],
                    "match": "all_exact",
                },
            }
        ]

    @pytest.mark.parametrize(
        ("filter_type", "value", "movie_info", "expected"),
        [
            ("Year", "custom|>=|2000", {"year": 2001}, True),
            ("Year", "custom|!=|2000", {"year": 2000}, False),
            ("Qty Played", "custom|<=|3", {"qty_played": 3}, True),
            ("Qty Played", "custom|!=|3", {"qty_played": 3}, False),
            (
                "Last Played",
                "custom|<=|2024-01-02",
                {"last_played": date(2024, 1, 2)},
                True,
            ),
            (
                "Last Played",
                "custom|!=|2024-01-02",
                {"last_played": date(2024, 1, 2)},
                False,
            ),
        ],
    )
    def test_saved_filter_local_matching_supports_search_operators(
        self, filter_type, value, movie_info, expected
    ):
        engine = FolderFilterEngine(MagicMock(), MagicMock())
        assert engine._matches_nfo_filter(filter_type, value, movie_info) is expected

    @pytest.fixture
    def settings_mock(self):
        settings = MagicMock()
        settings.settings_data_model.media_configs = [
            {"label": "Movies", "path": "movies"},
            {"label": "TV Shows", "path": "tv"},
        ]
        settings.settings_data_model.saved_filters = []
        settings.settings_data_model.tags = [
            {"tag": "Action", "color": "#ff0000"},
            {"tag": "Sci-Fi", "color": "#00ff00"},
            {"tag": "Favorite", "color": "#0000ff"},
        ]
        settings.settings_data_model.tag_store = None
        settings.saved_filters = []
        settings.tag_store = None
        return settings

    @pytest.fixture
    def nav_filters(self, qtbot, settings_mock):
        file_util = MagicMock(spec=FileUtil)
        nfo_util = MagicMock(spec=NfoParseUtil)
        engine = FolderFilterEngine(nfo_util, settings_mock.settings_data_model)
        engine.apply_filters = MagicMock(side_effect=engine.apply_filters)
        mock_log = MagicMock()
        widget = FolderFilters(engine, file_util, settings_mock, mock_log, LangEn())
        widget.build()
        qtbot.addWidget(widget)
        return widget

    def test_ui_initialization(self, nav_filters):
        """Verify that UI components are correctly initialized."""
        assert nav_filters.clear_search_button.toolTip().strip() == "Clear Filter"
        assert nav_filters.saved_filters_combo.count() >= 1
        assert (
            nav_filters.saved_filters_combo.itemText(0)
            == "- Select a Filter (Showing All) -"
        )
        # Starts with 1 row (placeholder)
        assert nav_filters.filter_table.rowCount() == 1
        placeholder = nav_filters.filter_table.cellWidget(0, 0)
        assert (
            placeholder.text()
            if placeholder
            else nav_filters.filter_table.item(0, 0).text()
        ) == "Select a filter from above dropdown"
        assert nav_filters.filter_table.columnCount() == 2
        assert nav_filters.filter_table.readonly is True

    def test_clicking_show_all_combo_clears_label_and_opens_popup(
        self, nav_filters, qtbot
    ):
        nav_filters.settings.settings_data_model.saved_filters = [
            {"name": "Example", "filters": []}
        ]
        nav_filters._refresh_saved_filters_combo()
        nav_filters.show()
        combo = nav_filters.saved_filters_combo

        qtbot.mouseClick(combo.lineEdit(), Qt.MouseButton.LeftButton)
        qtbot.wait(50)

        assert combo.currentIndex() == 0
        assert combo.currentText() == ""
        assert combo.view().isVisible()

        combo.setEditText("Example")
        assert combo.currentIndex() == combo.findText("Example")

    def test_saved_filter_combobox_popup_opens_once_after_release(
        self, nav_filters, qtbot
    ):
        nav_filters.show()
        combo = nav_filters.saved_filters_combo
        line_edit = combo.lineEdit()
        assert line_edit is not None

        qtbot.mousePress(line_edit, Qt.MouseButton.LeftButton)
        assert not combo.view().isVisible()

        qtbot.mouseRelease(line_edit, Qt.MouseButton.LeftButton)
        qtbot.wait(50)

        assert combo.view().isVisible()

    def test_saved_filter_combo_count_should_reflect_selected_media_folders(
        self, nav_filters, settings_mock, tmp_path
    ):
        store = DbFilters(
            settings_mock.settings_data_model,
            tmp_path / "filters.db",
        )
        store.replace_all([{"name": "Example", "filters": []}])
        with duckdb.connect(store.path_utils.normalize_path(store.db_path)) as con:
            con.execute(
                "UPDATE media_filters SET folder_counts = map(['movies', 'tv'], [3, 7]), "
                "total_count = 10 WHERE name = 'Example'"
            )
        settings_mock.settings_data_model.filter_store = store
        settings_mock.settings_data_model.saved_filters = store.list_filters()

        nav_filters._refresh_saved_filters_combo()
        combo = nav_filters.saved_filters_combo
        assert combo.itemText(combo.findData("Example")) == "Example (10)"

        # Select the first media folder label to trigger count filtering
        first_label = next(iter(nav_filters._media_label_to_paths.keys()))
        nav_filters.media_filter_combo.set_selected_items([first_label])
        nav_filters._refresh_saved_filters_combo()
        assert combo.itemText(combo.findData("Example")) == "Example (3)"

    def test_collect_filters(self, nav_filters):
        """Verify that filters are collected without tag filters."""
        nav_filters.filter_table.add_filter("Folder", "test_folder")

        mock_items = []
        nav_filters._apply_filters_internal(mock_items)

        # Check that apply_filters was called with the table filter only
        call_args = nav_filters.folder_nav_filters_filter.apply_filters.call_args
        filters = call_args[1]["filters"]
        assert any(
            f["filter"] == "Folder" and f["value"] == "test_folder" for f in filters
        )
        # No tag filters should be present
        assert not any(f["filter"] == "Tag" for f in filters)

    def test_cancel_active_filter_query_should_bound_shutdown_wait(
        self, nav_filters, monkeypatch
    ):
        monkeypatch.setattr(
            "MyVideoExplorer.folder_filter.folder_filter.FILTER_WORKER_SHUTDOWN_TIMEOUT_MS",
            50,
        )
        operation_started = Event()
        release_operation = Event()

        def delayed_operation(_cancellation):
            operation_started.set()
            release_operation.wait()

        worker = DbFilterWorker(1, delayed_operation)
        nav_filters._active_filter_worker = worker
        retain_db_filter_worker(worker)
        worker.start()
        assert operation_started.wait(timeout=1)

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(nav_filters.cancel_active_filter_query)
            try:
                with pytest.raises(
                    RuntimeError,
                    match="Folder filter worker exceeded shutdown timeout",
                ):
                    future.result(timeout=1)
            finally:
                release_operation.set()

        assert worker.wait(1000)

    def test_clear_search_button_clears_filter_text(self, nav_filters, qtbot):
        """Verify that clicking clear button clears the saved filters combo search text."""
        nav_filters.show()
        combo = nav_filters.saved_filters_combo
        line_edit = combo.lineEdit()
        assert line_edit is not None

        # Type some search text to enable the clear button
        line_edit.setText("some search text")
        qtbot.wait(50)

        assert nav_filters.clear_search_button.isEnabled()
        assert line_edit.text() == "some search text"

        with qtbot.waitSignal(nav_filters.clear_search_button.clicked):
            nav_filters.clear_search_button.click()

        assert line_edit.text() == ""
        assert not nav_filters.clear_search_button.isEnabled()

    def test_clear_filter_button_clears_active_saved_filter(
        self, nav_filters, settings_mock
    ):
        """Verify clearing an active saved filter resets its criteria and sort state."""
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "MyFilter",
                "filters": [{"filter": "Folder", "value": "my_movie"}],
                "sort_option": "z_a",
            }
        ]
        nav_filters._refresh_saved_filters_combo()
        combo = nav_filters.saved_filters_combo
        combo.setCurrentIndex(combo.findData("MyFilter"))

        assert nav_filters.filter_table.collect_filters() == [
            {"filter": "Folder", "value": "my_movie"}
        ]
        assert nav_filters.filter_criteria_button.isEnabled()

        filters_requested = []
        selection_changes = []
        sort_options = []
        nav_filters.filters_requested.connect(lambda: filters_requested.append(True))
        nav_filters.saved_filter_selection_changed.connect(selection_changes.append)
        nav_filters.filter_sort_option_changed.connect(sort_options.append)

        nav_filters.clear_search_button.click()

        assert combo.currentIndex() == 0
        assert combo.lineEdit().text() == ""
        assert nav_filters.filter_table.collect_filters() == []
        assert nav_filters.filter_table.rowCount() == 1
        assert not nav_filters.filter_criteria_button.isEnabled()
        assert filters_requested == [True]
        assert selection_changes == [False]
        assert sort_options == ["default"]

    def test_filter_criteria_button_opens_popup_with_criteria_table(self, nav_filters):
        assert nav_filters.filter_criteria_button.toolTip() == "View Filter Criteria"
        assert not nav_filters.filter_criteria_button.icon().isNull()

        nav_filters.filter_table.add_filter("Folder", "my_movie")
        nav_filters.filter_criteria_button.click()

        # Popup may not be created in headless mode
        if nav_filters._criteria_popup is not None:
            assert nav_filters._criteria_popup.isVisible()
            # The popup now uses FilterCriteriaDialog which contains its own FolderFilterTable
            popup_table = nav_filters._criteria_popup.findChild(FolderFilterTable)
            assert popup_table is not None
            nav_filters._criteria_popup.close()
        assert nav_filters.filter_table.collect_filters() == [
            {"filter": "Folder", "value": "my_movie"}
        ]

    def test_readonly_criteria_popup_should_refresh_group_visibility_and_edit(
        self, nav_filters, settings_mock, qtbot
    ):
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "First",
                "filters": [{"filter": "Folder", "value": "first"}],
                "sort_option": "manual",
                "group_id": 17,
                "is_visible": True,
            },
            {
                "name": "Second",
                "filters": [{"filter": "Title", "value": "second"}],
                "sort_option": "z_a",
                "group_id": 23,
                "is_visible": True,
            },
        ]
        settings_mock.settings_data_model.filter_store = SimpleNamespace(
            list_groups=lambda: [
                {"name": "Favorites", "group_id": 17},
                {"name": "Archive", "group_id": 23},
            ]
        )
        nav_filters._refresh_saved_filters_combo()
        combo = nav_filters.saved_filters_combo
        combo.setCurrentIndex(combo.findData("First"))
        nav_filters._show_filter_criteria()
        popup = nav_filters._criteria_popup
        assert popup is not None
        assert popup._readonly is True
        assert popup._group_combo is not None
        assert popup._group_combo.currentData() == 17

        combo.setCurrentIndex(combo.findData("Second"))
        settings_mock.settings_data_model.saved_filters[1]["is_visible"] = False
        nav_filters._refresh_criteria_dialog()

        assert popup.original_name == "Second"
        assert popup._filter_table is not None
        assert popup._filter_table.collect_filters() == [
            {"filter": "Title", "value": "second"}
        ]
        assert popup._sort_combo is not None
        assert popup._sort_combo.currentData() == "z_a"
        assert popup._group_combo.currentData() == 23
        assert popup._visible_checkbox is not None
        assert popup._visible_checkbox.isChecked() is False

        edit_button = next(
            button
            for button in popup.findChildren(QToolButton)
            if button.toolTip() == "Edit Filter"
        )
        with qtbot.waitSignal(nav_filters.edit_filter_requested) as blocker:
            edit_button.click()
        assert blocker.args == ["Second"]

    def test_apply_filters_logic(self, nav_filters, qtbot):
        """Verify apply_filters_requested calls the filter engine with correct data."""
        nav_filters.settings.settings_data_model.db_enabled.return_value = False

        nav_filters.root_folder = ["/root"]
        mock_items = [MagicMock()]

        # Capture the callback
        captured_callback = None

        def side_effect(path, depth=0, on_complete=None, **_callbacks):
            nonlocal captured_callback
            captured_callback = on_complete
            if on_complete:
                on_complete(mock_items)

        nav_filters.file_util.get_files_from_path_async.side_effect = side_effect

        # Set a filter
        nav_filters.filter_table.add_filter("Folder", "my_movie")

        # Mock the final callback
        on_complete_mock = MagicMock()
        with qtbot.waitSignal(nav_filters.loading_started):
            nav_filters.apply_filters(
                selected_folders=["/root/sub"], on_complete=on_complete_mock
            )

        nav_filters.file_util.get_files_from_path_async.assert_called_with(
            "/root/sub",
            on_complete=captured_callback,
            on_error=nav_filters.file_util.get_files_from_path_async.call_args.kwargs[
                "on_error"
            ],
            on_cancelled=nav_filters.file_util.get_files_from_path_async.call_args.kwargs[
                "on_cancelled"
            ],
        )
        # The final filter/sort pass runs in a worker, so the publish is async.
        qtbot.waitUntil(lambda: on_complete_mock.called)
        nav_filters.folder_nav_filters_filter.apply_filters.assert_called()
        on_complete_mock.assert_called()

    def test_apply_filters_superseded_scan_should_not_publish(self, nav_filters, qtbot):
        nav_filters.settings.settings_data_model.db_enabled.return_value = False
        pending_scans = []

        def capture_scan(path, depth=0, on_complete=None, **_callbacks):
            pending_scans.append((path, on_complete))

        nav_filters.file_util.get_files_from_path_async.side_effect = capture_scan
        old_results = MagicMock()
        new_results = MagicMock()
        old_folder = FileUtilModel("dir", "Old", "/old/Old")
        new_folder = FileUtilModel("dir", "New", "/new/New")

        nav_filters.filter_table.add_filter("Folder", "Old")
        nav_filters.apply_filters(["/old"], old_results)
        nav_filters.filter_table.setRowCount(0)
        nav_filters.filter_table.add_filter("Folder", "New")
        nav_filters.apply_filters(["/new"], new_results)

        pending_scans[1][1]([new_folder])
        pending_scans[0][1]([old_folder])

        # The final filter/sort pass runs in a worker, so the publish is async.
        qtbot.waitUntil(lambda: new_results.called)
        qtbot.wait(100)
        new_results.assert_called_once_with([new_folder])
        old_results.assert_not_called()
        assert nav_filters.folder_nav_filters_filter.apply_filters.call_args.kwargs[
            "filters"
        ] == [{"filter": "Folder", "value": "New"}]

    def test_db_mode_change_should_supersede_pending_filesystem_scan(
        self, nav_filters, qtbot
    ):
        nav_filters.settings.settings_data_model.db_enabled.return_value = False
        pending_scans = []
        nav_filters.file_util.get_files_from_path_async.side_effect = (
            lambda path, depth=0, on_complete=None, **_callbacks: pending_scans.append(
                on_complete
            )
        )
        stale_callback = MagicMock()
        latest_callback = MagicMock()
        nav_filters.filter_table.add_filter("Folder", "Old")
        nav_filters.apply_filters(["/old"], stale_callback)

        nav_filters.settings.settings_data_model.db_enabled.return_value = True
        nav_filters.filter_table.setRowCount(0)
        nav_filters.filter_table.add_filter("Folder", "New")
        latest_folder = FileUtilModel("dir", "New", "/new/New")
        nav_filters.db_filter.filter = MagicMock(return_value=[latest_folder])
        with qtbot.waitSignal(nav_filters.loading_started):
            nav_filters.apply_filters(["/new"], latest_callback)

        qtbot.waitUntil(lambda: latest_callback.called)
        nav_filters.db_filter.filter.assert_called_once_with(
            filters=[{"filter": "Folder", "value": "New"}],
            selected_folders=["/new"],
            cancellation=ANY,
        )
        pending_scans[0]([FileUtilModel("dir", "Old", "/old/Old")])

        latest_callback.assert_called_once_with([latest_folder])
        stale_callback.assert_not_called()

    def test_db_filter_failure_should_emit_scan_failed(self, nav_filters, qtbot):
        nav_filters.settings.settings_data_model.db_enabled.return_value = True
        nav_filters.db_filter.filter = MagicMock(
            side_effect=RuntimeError("database unavailable")
        )

        with qtbot.waitSignal(nav_filters.scan_failed) as failure:
            nav_filters.apply_filters(["/movies"])

        assert failure.args == ["database unavailable"]

    def test_destroyed_widget_should_not_publish_pending_scan(self, nav_filters, qtbot):
        file_util = cast(Any, MagicMock(spec=FileUtil))
        settings_state = MagicMock()
        settings_state.db_enabled.return_value = False
        settings_state.media_configs = []
        settings_state.saved_filters = []
        settings_state.filter_store = None
        settings = MagicMock()
        settings.settings_data_model = settings_state
        widget = FolderFilters(
            nav_filters.folder_nav_filters_filter,
            file_util,
            settings,
            nav_filters.log_util,
            nav_filters.lang,
        )
        pending_scans = []
        file_util.get_files_from_path_async.side_effect = (
            lambda path, depth=0, on_complete=None, **_callbacks: pending_scans.append(
                on_complete
            )
        )
        destroyed = []
        widget.destroyed.connect(lambda *_args: destroyed.append(True))
        completed = []

        widget.apply_filters(["/old"], lambda results: completed.append(results))
        widget.deleteLater()
        qtbot.waitUntil(lambda: bool(destroyed))
        pending_scans[0]([FileUtilModel("dir", "Old", "/old/Old")])

        assert completed == []

    def test_genre_changed_signal(self, qtbot):
        """Verify genre combo change emits signal in editable mode."""
        table = FolderFilterTable(["Sci-Fi", "Action"], [], readonly=False)
        qtbot.addWidget(table)
        table.add_filter("Genre")
        combo = table.cellWidget(0, 1)
        assert isinstance(combo, QComboBox)
        with qtbot.waitSignal(table.genre_changed) as blocker:
            combo.setCurrentText("Sci-Fi")
        assert blocker.args[0].data == "Sci-Fi"

    def test_media_changed_signal(self, qtbot):
        """Verify media combo change emits root folder signal in editable mode."""
        table = FolderFilterTable(
            [], [{"label": "Movies", "path": "movies"}], readonly=False
        )
        qtbot.addWidget(table)
        table.add_filter("Media")
        combo = table.cellWidget(0, 1)
        assert isinstance(combo, QComboBox)
        with qtbot.waitSignal(table.root_folder) as blocker:
            combo.setCurrentIndex(1)
        assert blocker.args[0].data == "movies"

    def test_load_filter_readonly(self, nav_filters, settings_mock):
        """Verify loading a filter shows readonly text labels and no edit/select widgets."""
        nav_filters.show()
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "MyFilter",
                "filters": [
                    {"filter": "Folder", "value": "my_movie"},
                    {"filter": "Genre", "value": "Sci-Fi"},
                    {"filter": "Tag", "value": "Favorite"},
                ],
            }
        ]
        nav_filters._refresh_saved_filters_combo()

        index = nav_filters.saved_filters_combo.findText("MyFilter")
        nav_filters.saved_filters_combo.setCurrentIndex(index)

        assert nav_filters.filter_table.rowCount() == 3
        assert nav_filters.filter_table.columnCount() == 2

        # Verify rows widgets for filter and value
        assert isinstance(nav_filters.filter_table.cellWidget(0, 0), QLabel)
        assert isinstance(nav_filters.filter_table.cellWidget(0, 1), QLabel)
        assert isinstance(nav_filters.filter_table.cellWidget(1, 0), QLabel)
        assert isinstance(nav_filters.filter_table.cellWidget(1, 1), QLabel)
        assert isinstance(nav_filters.filter_table.cellWidget(2, 0), QLabel)
        tag_cloud_widget = nav_filters.filter_table.cellWidget(2, 1)
        assert isinstance(tag_cloud_widget, FilterTagValueWidget)

        assert (
            cast(QLabel, nav_filters.filter_table.cellWidget(0, 0)).text().strip()
            == "Folder"
        )
        assert (
            cast(QLabel, nav_filters.filter_table.cellWidget(0, 1)).text().strip()
            == "my_movie"
        )
        assert (
            cast(QLabel, nav_filters.filter_table.cellWidget(1, 0)).text().strip()
            == "Genre"
        )
        assert (
            cast(QLabel, nav_filters.filter_table.cellWidget(1, 1)).text().strip()
            == "Sci-Fi"
        )
        assert (
            cast(QLabel, nav_filters.filter_table.cellWidget(2, 0)).text().strip()
            == "Tag"
        )
        assert tag_cloud_widget.get_tags() == ["Favorite"]
        assert nav_filters.filter_table.horizontalHeader().minimumSectionSize() >= 90
        assert nav_filters.filter_table.columnWidth(0) >= 90

        # Applying filters should pass all 3 loaded filter criteria to filter engine
        nav_filters._apply_filters_internal([])
        applied_filters = nav_filters.folder_nav_filters_filter.apply_filters.call_args[
            1
        ]["filters"]
        assert len(applied_filters) == 3
        assert {"filter": "Folder", "value": "my_movie"} in applied_filters
        assert {"filter": "Genre", "value": "Sci-Fi"} in applied_filters
        assert {
            "filter": "Tag",
            "value": encode_tag_filter_value(["Favorite"]),
        } in applied_filters

    def test_group_hiding_selected_filter_should_clear_criteria_once(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "Visible",
                "group_id": 1,
                "group_name": "First",
                "total_count": 3,
                "filters": [{"filter": "Folder", "value": "visible"}],
            },
            {
                "name": "Other",
                "group_id": 2,
                "group_name": "Second",
                "total_count": 3,
                "filters": [{"filter": "Folder", "value": "other"}],
            },
        ]
        nav_filters._refresh_saved_filters_combo()
        nav_filters.saved_filters_combo.setCurrentIndex(
            nav_filters.saved_filters_combo.findData("Visible")
        )
        assert nav_filters.filter_table.collect_filters() == [
            {"filter": "Folder", "value": "visible"}
        ]

        requests = []
        sort_observations = []
        nav_filters.filters_requested.connect(lambda: requests.append(True))
        nav_filters.filter_sort_option_changed.connect(
            lambda option: sort_observations.append(
                (option, nav_filters.filter_table.collect_filters())
            )
        )
        nav_filters._on_filter_group_action(2)

        assert nav_filters.saved_filters_combo.currentIndex() == 0
        assert nav_filters.filter_table.collect_filters() == []
        assert requests == [True]
        assert sort_observations == [("default", [])]
        header_index = nav_filters.saved_filters_combo.findData("__GROUP_HEADER__")
        model = cast(QStandardItemModel, nav_filters.saved_filters_combo.model())
        header_item = cast(Any, model.item(header_index))
        assert not header_item.flags() & Qt.ItemFlag.ItemIsSelectable

    def test_zero_count_selected_filter_should_reconcile_to_show_all(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "Temporary",
                "total_count": 2,
                "filters": [{"filter": "Folder", "value": "temporary"}],
            }
        ]
        nav_filters._refresh_saved_filters_combo()
        nav_filters.saved_filters_combo.setCurrentIndex(
            nav_filters.saved_filters_combo.findData("Temporary")
        )
        requests = []
        nav_filters.filters_requested.connect(lambda: requests.append(True))
        settings_mock.settings_data_model.saved_filters[0]["total_count"] = 0

        nav_filters._refresh_saved_filters_combo()

        assert nav_filters.saved_filters_combo.currentIndex() == 0
        assert nav_filters.filter_table.collect_filters() == []
        assert requests == [True]

    def test_deleted_selected_filter_should_reconcile_to_show_all(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "Deleted",
                "filters": [{"filter": "Folder", "value": "deleted"}],
            }
        ]
        nav_filters._refresh_saved_filters_combo()
        nav_filters.saved_filters_combo.setCurrentIndex(
            nav_filters.saved_filters_combo.findData("Deleted")
        )
        requests = []
        nav_filters.filters_requested.connect(lambda: requests.append(True))
        settings_mock.settings_data_model.saved_filters.clear()

        nav_filters._refresh_saved_filters_combo()

        assert nav_filters.saved_filters_combo.currentIndex() == 0
        assert nav_filters.filter_table.collect_filters() == []
        assert requests == [True]

    def test_saved_filter_sort_notification_should_follow_criteria_load(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "Ordered",
                "sort_option": "z_a",
                "filters": [{"filter": "Folder", "value": "loaded"}],
            }
        ]
        nav_filters._refresh_saved_filters_combo()
        observations = []
        nav_filters.filter_sort_option_changed.connect(
            lambda option: observations.append(
                (option, nav_filters.filter_table.collect_filters())
            )
        )

        nav_filters.saved_filters_combo.setCurrentIndex(
            nav_filters.saved_filters_combo.findData("Ordered")
        )

        assert observations == [("z_a", [{"filter": "Folder", "value": "loaded"}])]

    def test_rebuilding_media_combo_should_keep_one_menu_connection(self, nav_filters):
        show_popup = MagicMock()
        nav_filters.media_filter_combo.show_popup = show_popup

        nav_filters.refresh_media_combo()
        nav_filters.refresh_media_combo()
        nav_filters.media_filter_button.click()

        show_popup.assert_called_once_with(nav_filters.media_filter_button)

    def test_clear_saved_filter_resets_selection_and_criteria(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "MyFilter",
                "filters": [{"filter": "Folder", "value": "my_movie"}],
            }
        ]
        nav_filters._refresh_saved_filters_combo()
        selection_changes = []
        nav_filters.saved_filter_selection_changed.connect(selection_changes.append)

        index = nav_filters.saved_filters_combo.findText("MyFilter")
        nav_filters.saved_filters_combo.setCurrentIndex(index)
        assert selection_changes[-1] is True
        assert nav_filters.filter_table.collect_filters() == [
            {"filter": "Folder", "value": "my_movie"}
        ]

        nav_filters.clear_saved_filter()

        assert nav_filters.saved_filters_combo.currentIndex() == 0
        assert selection_changes[-1] is False
        assert nav_filters.filter_table.collect_filters() == []

    def test_selecting_show_all_clears_filter_and_requests_all_items(
        self, nav_filters, settings_mock, qtbot
    ):
        settings_mock.settings_data_model.saved_filters = [
            {
                "name": "MyFilter",
                "filters": [{"filter": "Folder", "value": "my_movie"}],
            }
        ]
        nav_filters._refresh_saved_filters_combo()
        nav_filters.saved_filters_combo.setCurrentIndex(
            nav_filters.saved_filters_combo.findText("MyFilter")
        )
        assert nav_filters.filter_table.collect_filters() == [
            {"filter": "Folder", "value": "my_movie"}
        ]

        with qtbot.waitSignal(nav_filters.filters_requested):
            nav_filters.saved_filters_combo.setCurrentIndex(0)

        assert nav_filters.filter_table.collect_filters() == []

    def test_settings_filters_tab_tag_selection_and_counts(self, qtbot):
        """Verify the compact filter list shows saved filters with correct criteria count and types."""
        state = MagicMock(spec=SettingsState)
        state.media_configs = []
        state.tags = []
        state.saved_filters = [
            {
                "name": "Action Only",
                "filters": [{"filter": "Tag", "value": "Action"}],
            }
        ]
        log = MagicMock()
        tag_store = MagicMock()
        tag_store.list_tags.return_value = [
            {"tag": "Action", "color": "#e74c3c"},
            {"tag": "Drama", "color": "#3498db"},
        ]
        tag_store.get_tag_counts.return_value = {"action": 12, "drama": 5}

        tab = SettingsFilterTab(state, log, LangEn(), tag_store=tag_store)
        qtbot.addWidget(tab)

        # Verify the compact table shows the filter
        table = tab._filter_table_widget
        assert table is not None
        assert table.rowCount() == 1
        name_item = table.item(0, SettingsFilterTab.COL_NAME)
        assert name_item is not None
        assert name_item.text() == "Action Only"
        count_item = table.item(0, SettingsFilterTab.COL_COUNT)
        assert count_item is not None
        assert count_item.text() == "-"
        criteria_count_item = table.item(0, SettingsFilterTab.COL_CRITERIA_COUNT)
        assert criteria_count_item is not None
        assert criteria_count_item.text() == "1"
        types_item = table.item(0, SettingsFilterTab.COL_TYPES)
        assert types_item is not None
        assert types_item.text() == "Tag"

    def test_settings_filters_tab_multi_tag_inline_cloud(self, qtbot):
        """Verify the compact filter list shows multiple criteria with correct count."""
        state = MagicMock(spec=SettingsState)
        state.media_configs = []
        state.tags = []
        state.saved_filters = [
            {
                "name": "Multi Tag Filter",
                "filters": [
                    {"filter": "Tag", "value": "Action"},
                    {"filter": "Tag", "value": "Drama"},
                ],
            }
        ]
        log = MagicMock()
        tag_store = MagicMock()
        tag_store.list_tags.return_value = [
            {"tag": "Action", "color": "#e74c3c"},
            {"tag": "Drama", "color": "#3498db"},
            {"tag": "Sci-Fi", "color": "#2ecc71"},
        ]
        tag_store.get_tag_counts.return_value = {"action": 10, "drama": 4, "sci-fi": 8}

        tab = SettingsFilterTab(state, log, LangEn(), tag_store=tag_store)
        qtbot.addWidget(tab)

        # Verify the compact table shows the filter with correct count
        table = tab._filter_table_widget
        assert table is not None
        assert table.rowCount() == 1
        count_item = table.item(0, SettingsFilterTab.COL_COUNT)
        assert count_item is not None
        assert count_item.text() == "-"
        criteria_count_item = table.item(0, SettingsFilterTab.COL_CRITERIA_COUNT)
        assert criteria_count_item is not None
        assert criteria_count_item.text() == "2"
        types_item = table.item(0, SettingsFilterTab.COL_TYPES)
        assert types_item is not None
        assert types_item.text() == "Tag"

    def test_multi_tag_row_auto_expands_height(self, qtbot):
        """Verify adding multiple tags to a Tag filter row auto-expands the row height and table height."""
        table = FolderFilterTable(
            genres=["Sci-Fi", "Action"],
            media_configs=[],
            readonly=False,
        )
        qtbot.addWidget(table)
        table.resize(300, 200)
        table.setColumnWidth(0, 95)
        table.setColumnWidth(1, 150)
        table.setColumnWidth(2, 35)

        # Add single tag
        table.add_filter("Tag", "Action")
        single_row_height = table.rowHeight(0)
        single_table_height = table.height()

        cloud_widget = table.cellWidget(0, 1)
        assert isinstance(cloud_widget, FilterTagValueWidget)

        # Add multiple tags to force multi-line wrapping
        many_tags = [
            "Drama",
            "Comedy",
            "Thriller",
            "Adventure",
            "Documentary",
            "Animation",
            "Sci-Fi",
        ]
        for tag in many_tags:
            cloud_widget.add_tag(tag)

        multi_row_height = table.rowHeight(0)
        multi_table_height = table.height()

        assert multi_row_height > single_row_height
        assert multi_table_height > single_table_height

        # Removing tags should shrink height back
        for tag in many_tags:
            cloud_widget.remove_tag(tag)

        shrunk_row_height = table.rowHeight(0)
        assert shrunk_row_height < multi_row_height

    def test_readonly_multi_tag_row_auto_expands_height(self, qtbot):
        """Verify readonly multi-tag filter table in nav auto-expands row height."""
        table = FolderFilterTable(
            genres=["Sci-Fi", "Action"],
            media_configs=[],
            readonly=True,
        )
        qtbot.addWidget(table)
        table.resize(280, 200)
        table.setColumnWidth(0, 95)
        table.setColumnWidth(1, 150)

        # Add single tag filter
        table.add_filter("Tag", "Action")
        single_h = table.rowHeight(0)

        # Clear and add multiple tags
        table.setRowCount(0)
        table.add_filter(
            "Tag",
            "Action, Drama, Comedy, Thriller, Adventure, Documentary, Animation, Sci-Fi",
        )
        multi_h = table.rowHeight(0)

        assert multi_h > single_h

    def test_settings_tab_add_extra_tags_expands_height(self, qtbot):
        """Verify the compact filter list shows a filter with tag criteria."""
        state = MagicMock(spec=SettingsState)
        state.media_configs = []
        state.tags = []
        state.saved_filters = [
            {
                "name": "My Filter",
                "filters": [
                    {"filter": "Tag", "value": "Action"},
                ],
            }
        ]
        log = MagicMock()
        tag_store = MagicMock()
        tag_store.list_tags.return_value = [
            {"tag": f"Tag{i}", "color": "#e74c3c"} for i in range(20)
        ]
        tag_store.get_tag_counts.return_value = {f"tag{i}": i for i in range(20)}

        tab = SettingsFilterTab(state, log, LangEn(), tag_store=tag_store)
        tab.resize(500, 600)
        tab.show()
        qtbot.addWidget(tab)
        qtbot.waitExposed(tab)

        # Verify the compact table shows the filter
        table = tab._filter_table_widget
        assert table is not None
        assert table.rowCount() == 1
        name_item = table.item(0, SettingsFilterTab.COL_NAME)
        assert name_item is not None
        assert name_item.text() == "My Filter"

    def test_stretch_column_resizing(self, qtbot):
        """Verify resizing the table recomputes row heights when columns stretch."""
        table = FolderFilterTable(
            genres=["Sci-Fi", "Action"],
            media_configs=[],
            readonly=True,
        )
        table.show()
        qtbot.addWidget(table)
        qtbot.waitExposed(table)

        table.add_filter(
            "Tag",
            "Action, Drama, Comedy, Thriller, Adventure, Documentary, Animation, Sci-Fi",
        )
        table.resize(200, 300)
        narrow_h = table.rowHeight(0)

        table.resize(600, 300)
        wide_h = table.rowHeight(0)

        assert narrow_h > wide_h

    def test_tag_item_text_is_hidden_underneath_cloud(self, qtbot):
        """Verify that QTableWidgetItem text is empty so it does not render under the tag cloud."""
        table = FolderFilterTable(
            genres=["Sci-Fi", "Action"],
            media_configs=[],
            readonly=False,
        )
        qtbot.addWidget(table)
        table.add_filter("Tag", "Action, Sci-Fi")

        item = table.item(0, 1)
        assert item is not None
        assert item.text() == ""
        assert item.data(Qt.ItemDataRole.UserRole) == encode_tag_filter_value(
            ["Action", "Sci-Fi"]
        )

        # Dynamically add another tag
        cloud = table.cellWidget(0, 1)
        assert isinstance(cloud, FilterTagValueWidget)
        cloud.add_tag("Drama")
        assert item.text() == ""
        assert item.data(Qt.ItemDataRole.UserRole) == encode_tag_filter_value(
            ["Action", "Sci-Fi", "Drama"]
        )

        # Verify readonly mode also hides underlying item text
        ro_table = FolderFilterTable(
            genres=["Sci-Fi", "Action"],
            media_configs=[],
            readonly=True,
        )
        qtbot.addWidget(ro_table)
        ro_table.add_filter("Tag", "Action, Sci-Fi")
        ro_item = ro_table.item(0, 1)
        assert ro_item is not None
        assert ro_item.text() == ""
        assert ro_item.data(Qt.ItemDataRole.UserRole) == encode_tag_filter_value(
            ["Action", "Sci-Fi"]
        )

    def test_tag_filter_with_literal_comma_should_round_trip(self, qtbot):
        tags = ["Rock, Paper", "Scissors"]
        table = FolderFilterTable(genres=[], media_configs=[], readonly=False)
        qtbot.addWidget(table)
        table.add_filter("Tag", encode_tag_filter_value(tags))

        assert table.collect_filters() == [
            {"filter": "Tag", "value": encode_tag_filter_value(tags)}
        ]

        restored = FolderFilterTable(genres=[], media_configs=[], readonly=True)
        qtbot.addWidget(restored)
        restored.add_filter("Tag", table.collect_filters()[0]["value"])

        cloud = restored.cellWidget(0, 1)
        assert isinstance(cloud, FilterTagValueWidget)
        assert cloud.get_tags() == tags

    def test_media_filter_with_duplicate_labels_should_preserve_all_paths(self, qtbot):
        media_configs = [
            {"label": "Movies", "path": "/library/one"},
            {"label": "Movies", "path": "/library/two"},
            {"label": "Series", "path": "/library/series"},
        ]
        table = FolderFilterTable(
            genres=[], media_configs=media_configs, readonly=False
        )
        qtbot.addWidget(table)
        table.add_filter("Media", "Movies")
        criteria = table.collect_filters()

        assert criteria == [
            {"filter": "media", "value": ["/library/one", "/library/two"]}
        ]

        items = [
            FileUtilModel(type="dir", name="One", full_path="/library/one/One"),
            FileUtilModel(type="dir", name="Two", full_path="/library/two/Two"),
            FileUtilModel(
                type="dir", name="Series", full_path="/library/series/Series"
            ),
        ]
        state = MagicMock()
        state.db_enabled.return_value = False
        filter_engine = FolderFilterEngine(MagicMock(), state)
        filtered = filter_engine.apply_filters(items, criteria)
        assert [item.name for item in filtered] == ["One", "Two"]

        readonly = FolderFilterTable(
            genres=[], media_configs=media_configs, readonly=True
        )
        qtbot.addWidget(readonly)
        readonly.add_filter("Media", ["/library/one", "/library/two"])
        assert readonly.collect_filters() == criteria

    def test_media_selector_should_collect_all_paths_for_duplicate_label(
        self, nav_filters, settings_mock
    ):
        settings_mock.settings_data_model.media_configs = [
            {"label": "Movies", "path": "/library/one"},
            {"label": "Movies", "path": "/library/two"},
        ]
        nav_filters._build_media_combo()
        nav_filters.media_filter_combo.set_selected_items(["Movies"])

        assert nav_filters.collect_media_filters() == [
            {"filter": "media", "value": ["/library/one", "/library/two"]}
        ]

    def test_public_filesystem_filter_should_deduplicate_normalized_paths_only(self):
        state = MagicMock()
        engine = FolderFilterEngine(MagicMock(), state)
        items = [
            FileUtilModel("dir", "Film", "/library\\Film/"),
            FileUtilModel("dir", "Duplicate", "/library/Film"),
            FileUtilModel("dir", "film", "/library/film"),
        ]

        unfiltered = engine.apply_filters(items, [])
        filtered = engine.apply_filters(items, [{"filter": "Folder", "value": "film"}])

        expected_paths = (
            ["/library\\Film/"]
            if os.name == "nt"
            else ["/library\\Film/", "/library/film"]
        )
        assert [item.full_path for item in unfiltered] == expected_paths
        assert {item.full_path for item in filtered} == set(expected_paths)

    def test_public_filesystem_filter_should_cache_metadata_per_request(self):
        state = MagicMock()
        engine = FolderFilterEngine(MagicMock(), state)
        engine._get_movie_info = MagicMock(
            return_value={"genres": ["Drama"], "actors": ["Jane Doe"]}
        )
        video = FileUtilModel("file", "movie.mkv", "/library/Film/movie.mkv", depth=2)
        filters = [
            {"filter": "Genre", "value": "Drama"},
            {"filter": "Actor", "value": "Jane"},
        ]

        results = engine.apply_filters([video], filters)

        assert [item.full_path for item in results] == ["/library/Film"]
        engine._get_movie_info.assert_called_once_with(video)

    def test_public_filesystem_filter_should_match_versioned_comma_tag(self):
        state = MagicMock()
        engine = FolderFilterEngine(MagicMock(), state)
        engine._get_movie_info = MagicMock(return_value={"tags": ["Rock, Paper"]})
        video = FileUtilModel("file", "movie.mkv", "/library/Film/movie.mkv", depth=2)

        results = engine.apply_filters(
            [video],
            [
                {
                    "filter": "Tag",
                    "value": encode_tag_filter_value(["Rock, Paper"]),
                }
            ],
        )

        assert [item.full_path for item in results] == ["/library/Film"]

    def test_legacy_comma_tag_should_decode_into_separate_tags(self, qtbot):
        legacy_value = "Drama, Sci-Fi"
        table = FolderFilterTable(genres=[], media_configs=[], readonly=False)
        qtbot.addWidget(table)
        table.add_filter("Tag", legacy_value)
        assert table.collect_filters() == [
            {
                "filter": "Tag",
                "value": encode_tag_filter_value(["Drama", "Sci-Fi"]),
            }
        ]

        engine = FolderFilterEngine(MagicMock(), MagicMock())
        engine._get_movie_info = MagicMock(return_value={"tags": ["Sci-Fi"]})
        video = FileUtilModel("file", "movie.mkv", "/library/Film/movie.mkv")
        results = engine.apply_filters(
            [video], [{"filter": "Tag", "value": legacy_value}]
        )

        assert [item.full_path for item in results] == ["/library/Film"]

    def test_public_filesystem_filter_should_apply_and_or_groups(self):
        metadata_by_path = {
            "/library/Drama/movie.mkv": {
                "genres": ["Drama"],
                "actors": ["Jane Doe"],
            },
            "/library/Comedy/movie.mkv": {
                "genres": ["Comedy"],
                "actors": ["Jane Doe"],
            },
            "/library/Other/movie.mkv": {
                "genres": ["Thriller"],
                "actors": ["Jane Doe"],
            },
            "/library/Actor/movie.mkv": {
                "genres": ["Drama"],
                "actors": ["John Doe"],
            },
        }
        engine = FolderFilterEngine(MagicMock(), MagicMock())
        engine._get_movie_info = MagicMock(
            side_effect=lambda item: metadata_by_path.get(item.full_path)
        )
        items = [
            FileUtilModel("file", "movie.mkv", path, depth=2)
            for path in metadata_by_path
        ]

        results = engine.apply_filters(
            items,
            [
                {"filter": "Genre", "value": "Drama"},
                {"filter": "Genre", "value": "Comedy"},
                {"filter": "Actor", "value": "Jane"},
            ],
        )

        assert {item.full_path for item in results} == {
            "/library/Drama",
            "/library/Comedy",
        }

    def test_public_filesystem_filter_should_reject_missing_metadata(self):
        engine = FolderFilterEngine(MagicMock(), MagicMock())
        engine._get_movie_info = MagicMock(return_value=None)
        video = FileUtilModel("file", "movie.mkv", "/library/Film/movie.mkv")

        results = engine.apply_filters([video], [{"filter": "Genre", "value": "Drama"}])

        assert results == []

    def test_unknown_media_filter_label_should_be_ignored(self, qtbot):
        table = FolderFilterTable(
            genres=[],
            media_configs=[{"label": "Movies", "path": "/library/movies"}],
            readonly=False,
        )
        qtbot.addWidget(table)
        table.add_filter("Media", "Unknown")

        assert table.collect_filters() == []

    def test_table_value_notifications_should_follow_rows_and_emit_once(self, qtbot):
        table = FolderFilterTable(
            genres=["Drama", "Comedy"],
            media_configs=[
                {"label": "Movies", "path": "/movies"},
                {"label": "Shows", "path": "/shows"},
            ],
            readonly=False,
        )
        qtbot.addWidget(table)
        table.add_filter("Folder", "remove me")
        table.add_filter("Genre", "Drama")
        table.add_filter("Media", "Movies")
        table.add_filter("Last Played", "yesterday")
        table.add_filter("Qty Played", "1")
        table.add_filter("Tag", encode_tag_filter_value(["Favorite"]))
        table.removeRow(0)
        changes = []
        table.cellChanged.connect(lambda row, column: changes.append((row, column)))

        genre_combo = cast(QComboBox, table.cellWidget(0, 1))
        genre_combo.setCurrentText("Comedy")
        assert changes == [(0, 1)]
        changes.clear()

        media_combo = cast(QComboBox, table.cellWidget(1, 1))
        media_combo.setCurrentText("Shows")
        assert changes == [(1, 1)]
        changes.clear()

        last_played = cast(Any, table.cellWidget(2, 1))
        last_played._preset_combo.setCurrentIndex(2)
        assert changes == [(2, 1)]
        changes.clear()

        qty_played = cast(Any, table.cellWidget(3, 1))
        qty_played._preset_combo.setCurrentIndex(2)
        assert changes == [(3, 1)]
        changes.clear()

        tag_cloud = cast(FilterTagValueWidget, table.cellWidget(4, 1))
        tag_cloud.add_tag("Action")
        assert changes == [(4, 1)]
        assert table.collect_filters()[-1] == {
            "filter": "Tag",
            "value": encode_tag_filter_value(["Favorite", "Action"]),
        }

    def test_removed_row_and_tag_edit_should_refresh_dialog_preview(self, qtbot):
        state = MagicMock()
        state.filter_store = MagicMock()
        state.filter_store.db_filter.matching_videos.return_value = [
            {
                "file_path": "/media/Film/movie.mkv",
                "media_folder": "/media",
                "media_id": 1,
                "title": "movie",
            }
        ]
        dialog = FilterCriteriaDialog(
            genres=[],
            media_configs=[],
            state=state,
            filters=[
                {"filter": "Folder", "value": "remove"},
                {
                    "filter": "Tag",
                    "value": encode_tag_filter_value(["Rock, Paper"]),
                },
            ],
            lang=LangEn(),
        )
        qtbot.addWidget(dialog)
        table = cast(FolderFilterTable, dialog._filter_table)

        table.removeRow(0)
        tag_cloud = cast(FilterTagValueWidget, table.cellWidget(0, 1))
        tag_cloud.add_tag("Action")
        qtbot.waitUntil(
            lambda: state.filter_store.db_filter.matching_videos.call_count >= 2
        )

        assert state.filter_store.db_filter.matching_videos.call_args.args[0] == [
            {
                "filter": "Tag",
                "value": encode_tag_filter_value(["Rock, Paper", "Action"]),
            }
        ]
        assert dialog._result_items == [
            {
                "file_path": "/media/Film/movie.mkv",
                "media_folder": "/media",
                "media_id": 1,
                "title": "movie",
            }
        ]

    def test_db_media_filter_should_return_folders_from_all_selected_roots(
        self, tmp_path, qtbot
    ):
        media_configs = []
        for index, root in enumerate(
            ("/library/one", "/library/two", "/library/other")
        ):
            db_path = tmp_path / f"media-{index}.duckdb"
            with duckdb.connect(db_path.as_posix()) as connection:
                connection.execute("CREATE TABLE media_file (file_path VARCHAR)")
                connection.execute(
                    "INSERT INTO media_file VALUES (?)", [f"{root}/Film/movie.mkv"]
                )
            media_configs.append(
                {
                    "label": "Movies" if index < 2 else "Other",
                    "path": root,
                    "db_path": db_path.as_posix(),
                }
            )

        table = FolderFilterTable(
            genres=[], media_configs=media_configs, readonly=False
        )
        qtbot.addWidget(table)
        table.add_filter("Media", "Movies")
        state = MagicMock()
        state.media_configs = media_configs
        state.get_db_path.side_effect = lambda config: config["db_path"]

        results = DbFilter(state).filter(table.collect_filters())

        assert {item.full_path for item in results} == {
            "/library/one/Film",
            "/library/two/Film",
        }

    def test_db_tag_query_should_preserve_literal_commas(self):
        value = encode_tag_filter_value(["Rock, Paper"])

        _, parameters = DbFilter(MagicMock()).build_query(
            [{"filter": "Tag", "value": value}]
        )

        assert parameters == ["rock, paper", "rock, paper"]

    def test_versioned_tag_should_round_trip_through_saved_filter_store(self, tmp_path):
        criteria = [
            {
                "filter": "Tag",
                "value": encode_tag_filter_value(["Rock, Paper", "Scissors"]),
            }
        ]
        store = DbFilters(MagicMock(), tmp_path / "saved-filters.duckdb")

        store.save_filter("Comma Tags", criteria)

        saved_filter = store.get_filter("Comma Tags")
        assert saved_filter is not None
        assert saved_filter["filters"] == criteria

    def test_add_tag_button_remains_at_end_and_does_not_overlap_first_tag(self, qtbot):
        """Verify Add Tag button remains at the end of the inline cloud and matches tag height."""
        table = FolderFilterTable(
            genres=["Sci-Fi", "Action"],
            media_configs=[],
            readonly=False,
        )
        table.show()
        qtbot.addWidget(table)
        qtbot.waitExposed(table)
        table.resize(400, 200)

        table.add_filter("Tag", "Action")
        cloud = table.cellWidget(0, 1)
        assert isinstance(cloud, FilterTagValueWidget)

        # Get tag button and add button
        buttons = cloud.findChildren(QToolButton)
        assert len(buttons) == 2  # 1 tag pill + 1 add button
        tag_btn = buttons[0]
        add_btn = buttons[1]

        def is_after(w1, w2) -> bool:
            # Returns True if w2 is placed after w1 in flow layout reading order
            r1 = w1.geometry()
            r2 = w2.geometry()
            return r2.y() > r1.y() or (r2.y() == r1.y() and r2.x() >= r1.right())

        # Verify add button is positioned after the first tag, not at (0, 0) overlapping it
        assert is_after(tag_btn, add_btn)
        # Verify height is compact and does not exceed tag pill height
        assert add_btn.sizeHint().height() <= tag_btn.sizeHint().height()

        # Add more tags dynamically
        cloud.add_tag("Comedy")
        buttons = cloud.findChildren(QToolButton)
        assert len(buttons) == 3
        first_tag_btn = buttons[0]
        second_tag_btn = buttons[1]
        add_btn = buttons[2]

        assert is_after(first_tag_btn, second_tag_btn)
        assert is_after(second_tag_btn, add_btn)

        # Remove a tag dynamically
        cloud.remove_tag("Action")
        buttons = cloud.findChildren(QToolButton)
        assert len(buttons) == 2
        remaining_tag_btn = buttons[0]
        add_btn = buttons[1]

        assert is_after(remaining_tag_btn, add_btn)
