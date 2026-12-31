from __future__ import annotations

import time
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt, QTimer

from MyVideoExplorer.folder_list.folder_list import FolderList
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.media_root_validation_result import (
    MediaRootValidationResult,
)


class TestFolderList:
    @pytest.fixture
    def folder_list(self, qtbot, tmp_path):
        file_util = MagicMock(spec=FileUtil)
        settings = MagicMock()
        media_root = tmp_path / "media"
        media_root.mkdir()
        settings.settings_data_model.media_configs = [
            {"label": "Test", "path": str(media_root)}
        ]

        def validate_roots(paths, on_complete=None, **_callbacks):
            if on_complete is not None:
                on_complete(MediaRootValidationResult(tuple(paths), (), ()))
            return MagicMock()

        file_util.validate_media_roots_async.side_effect = validate_roots
        mock_log = MagicMock()
        widget = FolderList(file_util, settings, mock_log, LangEn())
        # Prevent automatic refresh in build
        with patch.object(widget, "refresh"):
            widget.build()
        qtbot.addWidget(widget)
        return widget

    def test_ui_initialization(self, folder_list):
        """Verify that UI components are correctly initialized."""
        # Loading...
        assert folder_list.folder_list_view.count() == 1
        # Check if title label exists in layout (indirectly via build)
        assert folder_list._container.objectName() == "folderListContainer"
        assert folder_list._container.layout().itemAt(0).widget() is (
            folder_list.media_nav_search
        )
        assert folder_list._container.layout().itemAt(1).widget() is folder_list.header
        assert folder_list.media_nav_search_box.objectName() == "media_nav_search_box"

    def test_sort_order_change_should_reverse_cached_folders_without_sort_change(
        self, folder_list
    ):
        folder_list.update_folder_list_by_items(
            [
                FileUtilModel(type="dir", name="Zulu", full_path="/root/Zulu"),
                FileUtilModel(type="dir", name="Alpha", full_path="/root/Alpha"),
            ]
        )
        sort_changes = []
        folder_list.folder_sort_changed.connect(sort_changes.append)
        assert folder_list.folder_list_view.folder_paths() == [
            "/root/Alpha",
            "/root/Zulu",
        ]

        folder_list.header.sort_order_combo.setCurrentIndex(
            folder_list.header.sort_order_combo.findData(
                "desc", Qt.ItemDataRole.UserRole
            )
        )

        assert folder_list.folder_list_view.folder_paths() == [
            "/root/Zulu",
            "/root/Alpha",
        ]
        assert sort_changes == []

    def test_quick_search_enables_and_clearing_disables_clear_button(self, folder_list):
        assert not folder_list.clear_filter_button.isEnabled()

        folder_list.media_nav_search_box.setText("Alpha")
        assert folder_list.clear_filter_button.isEnabled()

        folder_list.media_nav_search.clear_search()
        assert not folder_list.clear_filter_button.isEnabled()

        options = folder_list.media_nav_search.options_dialog
        options.year_checkbox.setChecked(True)
        options.year_combo.setCurrentIndex(1)
        assert folder_list.clear_filter_button.isEnabled()

        folder_list.media_nav_search.clear_search()
        assert not folder_list.clear_filter_button.isEnabled()

    def test_clear_button_stays_enabled_until_saved_filter_is_cleared(
        self, folder_list
    ):
        folder_list.set_clear_filter_enabled(True)
        folder_list.media_nav_search_box.setText("Alpha")

        folder_list.media_nav_search.clear_search()
        assert folder_list.clear_filter_button.isEnabled()

        folder_list.set_clear_filter_enabled(False)
        assert not folder_list.clear_filter_button.isEnabled()

    def test_folder_help_tooltip_shows_usage_and_settings(self, folder_list):
        tooltip = folder_list.help_icon.toolTip()

        assert "Click a folder to view its contents" in tooltip
        assert "Use the folder picker to browse other directories" in tooltip
        assert "Loading from:" in tooltip

    def test_show_loading_state(self, folder_list):
        """Verify loading state displays correct text."""
        folder_list.folder_list_view.show_loading_state()
        assert folder_list.folder_list_view.count() == 1
        assert folder_list.folder_list_view.item(0).text().find("Loading...") != -1
        assert folder_list.folder_list_view.item(0).flags() == Qt.ItemFlag.NoItemFlags

    def test_show_empty_state_no_path(self, folder_list):
        """Verify empty state with no path."""
        folder_list.folder_list_view.show_empty_state()
        assert folder_list.folder_list_view.count() == 1
        assert "No folders found." in folder_list.folder_list_view.item(0).text()

    def test_show_empty_state_with_path(self, folder_list):
        """Verify empty state with a specific path."""
        test_path = "/some/empty/path"
        folder_list.folder_list_view.show_empty_state(test_path)
        assert folder_list.folder_list_view.count() == 1
        assert "No folders found under" in folder_list.folder_list_view.item(0).text()
        assert test_path in folder_list.folder_list_view.item(0).text().replace(
            "\\", "/"
        )

    def test_update_folder_list_by_path(self, folder_list, mock_folder_items):
        """Verify list population from path (mocked FileUtil)."""

        def side_effect(path, depth=0, on_complete=None, **_callbacks):
            if on_complete:
                on_complete(mock_folder_items)

        folder_list.file_util.get_files_from_path_async.side_effect = side_effect

        folder_list.update_folder_list_by_path("/dummy/path")

        # Only directories should be added (Folder A, Folder B)
        assert folder_list.folder_list_view.count() == 2
        assert "Folder A" in folder_list.folder_list_view.item(0).text()
        assert "Folder B" in folder_list.folder_list_view.item(1).text()
        assert (
            folder_list.folder_list_view.item(0).data(Qt.ItemDataRole.UserRole)
            == "/path/to/Folder A"
        )

    def test_scan_failure_should_replace_loading_state_with_error(self, folder_list):
        failure = FileScanFailure([], [FileScanIssue("/media", "access denied")])

        def fail_scan(path, depth=0, on_complete=None, on_error=None, **_callbacks):
            assert on_error is not None
            on_error(failure)

        folder_list.file_util.get_files_from_path_async.side_effect = fail_scan

        folder_list.update_folder_list_by_path("/media")

        assert folder_list.folder_list_view.count() == 1
        assert "Folder scan incomplete" in folder_list.folder_list_view.item(0).text()
        assert "access denied" in folder_list.folder_list_view.item(0).text()

    def test_update_folder_list_by_items(self, folder_list, mock_folder_items):
        """Verify list population from provided items."""
        folder_list.update_folder_list_by_items(mock_folder_items)
        assert folder_list.folder_list_view.count() == 2
        assert "Folder A" in folder_list.folder_list_view.item(0).text()

    def test_set_selected_folder(self, folder_list, mock_folder_items):
        """Verify programmatic selection of a folder."""
        folder_list.update_folder_list_by_items(mock_folder_items)
        target_path = "/path/to/Folder B"

        folder_list.set_selected_folder(target_path)

        assert folder_list.folder_list_view.currentRow() == 1
        assert (
            folder_list.folder_list_view.currentItem().data(Qt.ItemDataRole.UserRole)
            == target_path
        )

    def test_selected_folder_should_match_normalized_windows_path_identity(
        self, folder_list
    ):
        folder_list.update_folder_list_by_items(
            [FileUtilModel(type="dir", name="Film", full_path="C:/Media/Film")]
        )

        folder_list.set_selected_folder("c:\\media\\film")

        assert folder_list.folder_list_view.currentRow() == 0

    def test_set_empty_selection_preserves_folder_history(
        self, folder_list, mock_folder_items
    ):
        folder_list.update_folder_list_by_items(mock_folder_items)
        selected_folder = "/path/to/Folder A"
        folder_list.set_selected_folder(selected_folder)

        folder_list.set_selected_folder("")

        assert folder_list.folder_list_view.currentRow() == -1
        assert folder_list.navigation_controller._folder_history == [selected_folder]

    def test_select_next_folder(self, folder_list, mock_folder_items, qtbot):
        """Verify navigation to the next folder."""
        folder_list.update_folder_list_by_items(mock_folder_items)
        folder_list.folder_list_view.setCurrentRow(0)

        with qtbot.waitSignal(folder_list.folder_list_view.folder_selected) as blocker:
            folder_list.select_next_folder(1)

        assert folder_list.folder_list_view.currentRow() == 1
        assert blocker.args[0].data == "/path/to/Folder B"

    def test_on_folder_item_clicked(self, folder_list, mock_folder_items, qtbot):
        """Verify signal emission on item click."""
        folder_list.update_folder_list_by_items(mock_folder_items)
        item = folder_list.folder_list_view.item(0)

        with qtbot.waitSignal(folder_list.folder_list_view.folder_selected) as blocker:
            folder_list.folder_list_view.itemClicked.emit(item)

        assert blocker.args[0].data == "/path/to/Folder A"

    def test_nested_folder_prefixes(self, folder_list, mock_nested_folder_items):
        """Verify that depth translates to prefixes in the list."""
        folder_list.update_folder_list_by_items(mock_nested_folder_items)
        assert folder_list.folder_list_view.count() == 2

        # Root (depth 0)
        assert folder_list.folder_list_view.item(0).text() == " Root"
        # Subfolder (depth 1)
        assert folder_list.folder_list_view.item(1).text() == "  ・ Subfolder"

    def test_path_depths_for_database_and_search_results(self, folder_list):
        """Keep hierarchy depths derived by database and search result builders."""
        folder_list.settings.settings_data_model.media_configs = [{"path": "/path/to"}]
        items = [
            FileUtilModel(
                type="dir",
                name="Season 1",
                full_path="/path/to/TV/Season 1",
                depth=1,
            ),
            FileUtilModel(
                type="dir",
                name="TV",
                full_path="/path/to/TV",
                depth=0,
            ),
            FileUtilModel(
                type="dir",
                name="Movies",
                full_path="/path/to/Movies",
                depth=0,
            ),
        ]

        folder_list.update_folder_list_by_items(items)

        assert [
            folder_list.folder_list_view.item(row).text()
            for row in range(folder_list.folder_list_view.count())
        ] == [" Movies", " TV", "  ・ Season 1"]

    def test_derived_ancestor_icon_survives_icon_refresh(self, folder_list):
        item = FileUtilModel(
            type="dir",
            name="TV",
            full_path="/path/to/TV",
            icon_name="fa6s.folder-open",
        )

        folder_list.update_folder_list_by_items([item])
        folder_list.folder_list_view.refresh_icons(lambda _: "fa6s.star")

        assert (
            folder_list.folder_list_view.item(0).data(Qt.ItemDataRole.UserRole + 1)
            == "fa6s.folder-open"
        )

    def test_icon_lookup_should_choose_most_specific_component_root(self, folder_list):
        folder_list.settings.settings_data_model.media_configs = [
            {"path": "/media", "icon": "fa6s.film"},
            {"path": "/media/movies", "icon": "fa6s.star"},
        ]

        assert folder_list._get_icon_for_path("/media/movies/Film") == "fa6s.star"
        assert folder_list._get_icon_for_path("/media/movies-old/Film") == "fa6s.film"

    def test_refresh_without_valid_media_should_show_active_empty_state(
        self, folder_list
    ):
        folder_list.settings.settings_data_model.media_configs = []

        folder_list.refresh("/root", force=True)

        assert folder_list.stack.currentWidget() is folder_list.folder_list_view
        assert (
            folder_list.folder_list_view.item(0).text()
            == folder_list.lang.ui.folder_list.empty_state_no_media
        )
        folder_list.file_util.validate_media_roots_async.assert_not_called()
        folder_list.file_util.get_files_from_path_async.assert_not_called()

    def test_empty_population_without_configured_roots_should_show_no_media_state(
        self, folder_list
    ):
        folder_list.settings.settings_data_model.media_configs = []

        folder_list.populate_view([])

        assert folder_list.folder_list_view.item(0).text() == (
            folder_list.lang.ui.folder_list.empty_state_no_media
        )
        assert folder_list.stack.currentWidget() is folder_list.folder_list_view
        folder_list.file_util.validate_media_roots_async.assert_not_called()

    def test_refresh_asynchronous(self, folder_list, qtbot):
        """Verify refresh owns both the loading and async population transitions."""
        test_path = "/refresh/path"
        mock_items = [
            FileUtilModel(
                type="dir",
                name="Refreshed",
                full_path="/refresh/path/Refreshed",
                depth=0,
            )
        ]
        pending_completions = []

        def side_effect(path, depth=0, on_complete=None, **_callbacks):
            pending_completions.append(on_complete)

        folder_list.file_util.get_files_from_path_async.side_effect = side_effect

        folder_list.refresh(test_path, force=True)

        folder_list.file_util.get_files_from_path_async.assert_called_once()
        assert folder_list.folder_list_view.item(0).text().find("Loading...") != -1

        pending_completions[0](mock_items)

        assert "Refreshed" in folder_list.folder_list_view.item(0).text()
        assert folder_list.folder_list_view.count() == 1

    def test_refresh_should_wait_for_root_validation_before_scanning(self, folder_list):
        pending_validations = []
        validation_handle = MagicMock()

        def defer_validation(paths, on_complete=None, **_callbacks):
            pending_validations.append(on_complete)
            return validation_handle

        folder_list.file_util.validate_media_roots_async.side_effect = defer_validation

        folder_list.refresh("/refresh/path", force=True)

        folder_list.file_util.validate_media_roots_async.assert_called_once()
        folder_list.file_util.get_files_from_path_async.assert_not_called()
        assert folder_list._active_root_validation is validation_handle

        root = folder_list.settings.settings_data_model.media_configs[0]["path"]
        pending_validations[0](MediaRootValidationResult((root,), (), ()))

        folder_list.file_util.get_files_from_path_async.assert_called_once()
        assert folder_list.file_util.get_files_from_path_async.call_args.args[0] == (
            "/refresh/path"
        )
        assert folder_list._active_root_validation is None

    def test_refresh_with_only_invalid_roots_should_show_no_media_state(
        self, folder_list
    ):
        def invalid_roots(paths, on_complete=None, **_callbacks):
            if on_complete is not None:
                on_complete(MediaRootValidationResult((), tuple(paths), ()))
            return MagicMock()

        folder_list.file_util.validate_media_roots_async.side_effect = invalid_roots

        folder_list.refresh("/refresh/path", force=True)

        assert folder_list.folder_list_view.item(0).text() == (
            folder_list.lang.ui.folder_list.empty_state_no_media
        )
        folder_list.file_util.get_files_from_path_async.assert_not_called()

    def test_root_validation_failure_should_show_scan_error(self, folder_list):
        pending_errors = []

        def defer_validation(_paths, on_error=None, **_callbacks):
            pending_errors.append(on_error)
            return MagicMock()

        folder_list.file_util.validate_media_roots_async.side_effect = defer_validation

        folder_list.refresh("/refresh/path", force=True)
        pending_errors[0](OSError("share unavailable"))

        assert "Folder scan incomplete" in folder_list.folder_list_view.item(0).text()
        assert "share unavailable" in folder_list.folder_list_view.item(0).text()
        folder_list.file_util.get_files_from_path_async.assert_not_called()

    def test_refresh_should_discard_stale_root_validation(self, folder_list):
        pending_validations = []

        def defer_validation(paths, on_complete=None, **_callbacks):
            handle = MagicMock()
            pending_validations.append((on_complete, handle))
            return handle

        folder_list.file_util.validate_media_roots_async.side_effect = defer_validation
        root = folder_list.settings.settings_data_model.media_configs[0]["path"]

        folder_list.refresh("/old", force=True)
        folder_list.refresh("/new", force=True)

        pending_validations[0][1].cancel.assert_called_once()
        pending_validations[0][0](MediaRootValidationResult((root,), (), ()))
        folder_list.file_util.get_files_from_path_async.assert_not_called()
        assert folder_list._active_root_validation is pending_validations[1][1]

        pending_validations[1][0](MediaRootValidationResult((root,), (), ()))

        folder_list.file_util.get_files_from_path_async.assert_called_once()
        assert folder_list.file_util.get_files_from_path_async.call_args.args[0] == (
            "/new"
        )

    def test_refresh_delayed_validation_keeps_ui_responsive(
        self, qtbot, tmp_path, monkeypatch
    ):
        media_root = tmp_path / "media"
        media_root.mkdir()
        child = media_root / "Child"
        child.mkdir()
        settings = MagicMock()
        settings.settings_data_model.media_configs = [
            {"label": "Test", "path": str(media_root)}
        ]
        file_util = FileUtil(MagicMock())
        widget = FolderList(file_util, settings, MagicMock(), LangEn())
        widget.build()
        qtbot.addWidget(widget)
        original_probe = file_util._is_media_root
        ticks = [0]
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.__setitem__(0, ticks[0] + 1))
        timer.start(5)

        def delayed_probe(path: str) -> bool:
            time.sleep(0.05)
            return original_probe(path)

        monkeypatch.setattr(file_util, "_is_media_root", delayed_probe)

        try:
            widget.refresh(str(media_root), force=True)

            expected_path = file_util.path_utils.normalize_path(child)
            qtbot.waitUntil(
                lambda: widget.folder_list_view.folder_paths() == [expected_path],
                timeout=5000,
            )

            assert ticks[0] > 0
        finally:
            timer.stop()
            file_util.close()

    def test_refresh_new_root_should_discard_older_scan_completion(self, folder_list):
        pending_completions = []
        folder_list.file_util.get_files_from_path_async.side_effect = (
            lambda path, depth=0, on_complete=None, **_callbacks: (
                pending_completions.append((path, on_complete))
            )
        )
        old_folder = FileUtilModel(
            type="dir", name="Old", full_path="/old/Old", depth=0
        )
        new_folder = FileUtilModel(
            type="dir", name="New", full_path="/new/New", depth=0
        )

        folder_list.refresh("/old", force=True)
        folder_list.refresh("/new", force=True)

        pending_completions[0][1]([old_folder])
        assert folder_list.folder_list_view.item(0).text().find("Loading...") != -1

        pending_completions[1][1]([new_folder])

        assert folder_list.folder_list_view.folder_paths() == ["/new/New"]

    def test_sorting_folders_by_name(self, folder_list):
        """Verify that folders are sorted by name within the same depth."""
        # Create items in unsorted order, maintaining a valid pre-order traversal
        # B's children should be D and C (unsorted)
        items = [
            FileUtilModel(type="dir", name="A", full_path="/A", depth=0),
            FileUtilModel(type="dir", name="B", full_path="/B", depth=0),
            FileUtilModel(type="dir", name="D", full_path="/B/D", depth=1),
            FileUtilModel(type="dir", name="C", full_path="/B/C", depth=1),
        ]

        folder_list.update_folder_list_by_items(items)

        # Expected order:
        # A (0)
        # B (0)
        #   C (1)
        #   D (1)

        assert folder_list.folder_list_view.count() == 4
        assert folder_list.folder_list_view.item(0).text().strip() == "A"
        assert folder_list.folder_list_view.item(1).text().strip() == "B"
        assert (
            folder_list.folder_list_view.item(2).text().replace("・", "").strip() == "C"
        )
        assert (
            folder_list.folder_list_view.item(3).text().replace("・", "").strip() == "D"
        )

    def test_apply_theme(self, folder_list):
        """Verify that applying theme updates styles and fonts."""
        with (
            patch.object(
                folder_list._container, "setStyleSheet"
            ) as mock_set_style_container,
            patch.object(folder_list.folder_list_view, "setStyleSheet"),
            patch.object(
                APP_THEME, "container_qss", return_value="container { color: red; }"
            ),
            patch.object(APP_THEME, "list_qss", return_value="list { color: green; }"),
            patch.object(
                APP_THEME, "label_qss", return_value="label { color: black; }"
            ),
        ):
            # APP_THEME is a property, so we cannot patch it directly on the instance easily
            # But we can patch the underlying config if needed, or just let it use the defaults.
            # The test checks font family "Arial" which needs the theme to have it.
            # But APP_THEME is a real object here.

            # Instead of patching APP_THEME, let's just assert on the outcome if possible,
            # or patch the methods that return QSS.

            # The font family in FolderList is taken from APP_THEME.font_family.
            # If we don't patch it, it will be the real one.

            folder_list.apply_theme()

            mock_set_style_container.assert_called_with("container { color: red; }")
            # We cannot easily change APP_THEME.font_family in the real object,
            # so we check if it was set to the *current* APP_THEME.font_family.
            assert folder_list.folder_list_view.font().family() in APP_THEME.font_family
            font = folder_list.folder_list_view.font()
            size = font.pointSize() if font.pointSize() != -1 else font.pixelSize()
            assert size == APP_THEME.font_size

    def test_help_tooltip(self, folder_list):
        """Verify the help tooltip contains expected information."""
        strings = folder_list.lang.ui.folder_list
        strings.folder = "localized folder"
        strings.folders = "localized folders"
        strings.database = "localized database"
        strings.databases = "localized databases"
        strings.file_system = "localized file system"
        folder_list.settings.settings_data_model.media_configs = [
            {"label": "M1", "path": "/p1"},
            {"label": "M2", "path": "/p2"},
        ]
        folder_list.settings.settings_data_model.db_enabled.return_value = True

        folder_list._update_help_tooltip()

        tooltip = folder_list.help_icon.toolTip()
        assert f"Checking 2 media {strings.folders}" in tooltip
        assert f"Loading from: 2 {strings.databases}" in tooltip

        folder_list.settings.settings_data_model.media_configs = [
            {"label": "M1", "path": "/p1"}
        ]
        folder_list._update_help_tooltip()

        tooltip = folder_list.help_icon.toolTip()
        assert f"Checking 1 media {strings.folder}" in tooltip
        assert f"Loading from: 1 {strings.database}" in tooltip

        folder_list.settings.settings_data_model.db_enabled.return_value = False
        folder_list._update_help_tooltip()

        tooltip = folder_list.help_icon.toolTip()
        assert f"Loading from: {strings.file_system}" in tooltip

    def test_help_tooltip_updates_on_signal(self, folder_list):
        """Verify the help tooltip updates when settings_changed is emitted."""
        # 1. Connect
        folder_list.connect_sigs()

        # 2. Get the callback
        connect_mock = folder_list.settings.settings_data_model.settings_changed.connect
        callback = connect_mock.call_args[0][0]

        # 3. Setup initial state
        folder_list.settings.settings_data_model.db_enabled.return_value = True
        folder_list._update_help_tooltip()
        assert "Loading from: " in folder_list.help_icon.toolTip()

        # 4. Change state and trigger callback
        folder_list.settings.settings_data_model.db_enabled.return_value = False
        callback(None)  # Trigger signal

        assert "Loading from: File System" in folder_list.help_icon.toolTip()
