from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy

from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel


class TestFileList:
    @pytest.fixture
    def file_list(self, qtbot):
        file_util = MagicMock(spec=FileUtil)
        mock_log = MagicMock()
        widget = FileList(file_util, mock_log, LangEn())
        widget.build()
        qtbot.addWidget(widget)
        return widget

    def test_ui_initialization(self, file_list):
        """Verify that UI components are correctly initialized."""
        assert file_list.file_list_view.count() == 0
        assert file_list._container is not None
        # Check title label text indirectly if possible or by accessing it if it was stored
        # Since it's not stored as an attribute, we'd have to find it in the layout
        # Note: _container might be the one containing labels
        labels = file_list._container.findChildren(
            pytest.importorskip("PySide6.QtWidgets").QLabel
        )
        assert any("Folder Contents:" in label.text() for label in labels)

    def test_update_file_list(self, file_list, mock_file_items):
        """Verify list population from path (mocked FileUtil)."""
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=mock_file_items, status="ok"
        )

        file_list.update_file_list("/dummy/path")

        assert file_list.file_list_view.count() == 3
        assert "video1.mp4" in file_list.file_list_view.item(0).text()
        assert "video2.mkv" in file_list.file_list_view.item(1).text()
        assert "readme.txt" in file_list.file_list_view.item(2).text()
        assert (
            file_list.file_list_view.item(0).data(Qt.ItemDataRole.UserRole)
            == "/path/to/video1.mp4"
        )
        assert "Files in folder: 3" in file_list.help_icon.toolTip()
        # The formatting might have changed slightly due to whitespace/newlines
        assert "File List Usage:" in file_list.help_icon.toolTip()

    def test_set_selected_file(self, file_list, mock_file_items):
        """Verify programmatic selection of a file."""
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=mock_file_items, status="ok"
        )
        file_list.update_file_list("/dummy/path")

        target_path = "/path/to/video2.mkv"
        file_list.set_selected_file(target_path)

        assert file_list.file_list_view.currentRow() == 1
        assert (
            file_list.file_list_view.currentItem().data(Qt.ItemDataRole.UserRole)
            == target_path
        )

    def test_emit_file_selected(self, file_list, mock_file_items, qtbot):
        """Verify a user mouse selection emits the selected file."""
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=mock_file_items, status="ok"
        )
        file_list.update_file_list("/dummy/path")
        file_list.show()

        view = file_list.file_list_view
        item = view.item(0)

        with qtbot.waitSignal(file_list.file_selected_intent) as blocker:
            qtbot.mouseClick(
                view.viewport(),
                Qt.MouseButton.LeftButton,
                pos=view.visualItemRect(item).center(),
            )

        assert blocker.args[0].data == "/path/to/video1.mp4"

    def test_refresh(self, file_list, mock_file_items):
        """Verify refresh calls update_file_list."""
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=mock_file_items, status="ok"
        )

        file_list.refresh("/refresh/path")

        cast(MagicMock, file_list.file_util.get_child_files_result).assert_called_with(
            "/refresh/path"
        )
        assert file_list.file_list_view.count() == 3

    def test_refresh_different_folder_should_reload(self, file_list, mock_file_items):
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=mock_file_items, status="ok"
        )

        file_list.refresh("/first/path")
        file_list.refresh("/second/path")

        assert (
            cast(MagicMock, file_list.file_util.get_child_files_result).call_count == 2
        )
        assert file_list.file_list_view.property("current_folder") == "/second/path"

    def test_refresh_same_folder_should_reload_only_when_forced_and_restore_selection(
        self, file_list, mock_file_items
    ):
        added_item = FileUtilModel(
            type="file", name="video3.mp4", full_path="/path/to/video3.mp4"
        )
        file_list.file_util.get_child_files_result.side_effect = [
            SimpleNamespace(items=mock_file_items, status="ok"),
            SimpleNamespace(
                items=[mock_file_items[1], mock_file_items[2], added_item],
                status="ok",
            ),
            SimpleNamespace(items=[], status="ok"),
        ]

        file_list.refresh("/refresh/path")
        file_list.set_selected_file("/path/to/video2.mkv")
        file_list.refresh("/refresh/path")
        assert (
            cast(MagicMock, file_list.file_util.get_child_files_result).call_count == 1
        )

        file_list.refresh("/refresh/path", force=True)

        assert (
            cast(MagicMock, file_list.file_util.get_child_files_result).call_count == 2
        )
        assert file_list.file_list_view.count() == 3
        assert {
            file_list.file_list_view.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(file_list.file_list_view.count())
        } == {
            "/path/to/video2.mkv",
            "/path/to/readme.txt",
            "/path/to/video3.mp4",
        }
        assert file_list.file_list_view.currentRow() == 0
        assert (
            file_list.file_list_view.currentItem().data(Qt.ItemDataRole.UserRole)
            == "/path/to/video2.mkv"
        )

        file_list.refresh("/refresh/path", force=True)
        assert file_list.file_list_view.count() == 0
        assert file_list.file_list_view.currentRow() == -1

    def test_keyboard_selection_should_emit_once_and_programmatic_selection_should_not(
        self, file_list, mock_file_items, qtbot
    ):
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=mock_file_items, status="ok"
        )
        file_list.update_file_list("/dummy/path")
        view = file_list.file_list_view
        spy = QSignalSpy(file_list.file_selected_intent)
        file_list.show()

        file_list.set_selected_file("/path/to/video1.mp4")
        assert spy.count() == 0

        view.setFocus()
        qtbot.keyClick(view, Qt.Key.Key_Right)

        assert spy.count() == 1
        assert spy.at(0)[0].data == "/path/to/video2.mkv"

        file_list.connect_sigs()
        file_list.connect_sigs()
        qtbot.keyClick(view, Qt.Key.Key_Right)
        assert spy.count() == 2
        assert spy.at(1)[0].data == "/path/to/readme.txt"

        file_list.set_selected_file("/path/to/missing.mp4")
        assert file_list.file_list_view.currentRow() == -1
        assert spy.count() == 2

    def test_empty_folder_transitions_should_reset_and_restore_presentation(
        self, file_list, mock_file_items
    ):
        file_list.file_util.get_child_files_result.side_effect = [
            SimpleNamespace(items=mock_file_items, status="ok"),
            SimpleNamespace(items=[], status="ok"),
            SimpleNamespace(items=mock_file_items, status="ok"),
        ]

        file_list.update_file_list("/populated")
        file_list.set_selected_file("/path/to/video1.mp4")
        file_list.update_file_list("")

        assert file_list.title_label.text() == file_list.lang.ui.file_list.title
        assert file_list.help_icon.toolTip() == file_list.lang.ui.file_list.tooltip
        assert file_list.explorer_button.isHidden()
        assert file_list.file_list_view.count() == 0
        assert file_list.file_list_view.currentRow() == -1

        file_list.update_file_list("/empty")
        assert file_list.title_label.text() == "Folder Contents: (0)"
        assert "Files in folder: 0" in file_list.help_icon.toolTip()
        assert not file_list.explorer_button.isHidden()

        file_list.update_file_list("/populated")
        assert file_list.title_label.text() == "Folder Contents: (3)"
        assert not file_list.explorer_button.isHidden()

    def test_failed_directory_listing_should_not_look_like_empty_folder(
        self, file_list
    ):
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=[], status="unreadable"
        )

        file_list.update_file_list("/inaccessible")

        assert file_list.title_label.text() == (
            file_list.lang.ui.file_list.title_unavailable
        )
        assert file_list.lang.ui.file_list.error_unreadable in (
            file_list.help_icon.toolTip()
        )

    def test_partial_directory_listing_should_show_incomplete_state(
        self, file_list, mock_file_items
    ):
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=mock_file_items[:1], status="partial"
        )

        file_list.update_file_list("/partially-readable")

        assert file_list.file_list_view.count() == 1
        assert file_list.title_label.text() == (
            file_list.lang.ui.file_list.title_with_partial_count.format(count=1)
        )
        assert file_list.lang.ui.file_list.error_partial in (
            file_list.help_icon.toolTip()
        )

    def test_item_tooltip_should_use_localized_strings(self, file_list):
        strings = file_list.lang.ui.file_list
        strings.file_type_unknown = "Localized unknown"
        strings.tooltip_item = "Localized: {name}|{type}|{path}"
        file_list.file_util.get_child_files_result.return_value = SimpleNamespace(
            items=[
                FileUtilModel(
                    type="file", name="video.mkv", full_path="/videos/video.mkv"
                )
            ],
            status="ok",
        )

        file_list.update_file_list("/videos")

        assert file_list.file_list_view.item(0).toolTip() == (
            "Localized: video.mkv|Localized unknown|/videos/video.mkv"
        )

    def test_icon_size_should_follow_font_and_fit_viewport(self, file_list):
        view = file_list.file_list_view
        for font_size in (8, 24):
            with patch("MyVideoExplorer.file_list.file_list_view.APP_THEME") as theme:
                theme.font_size = font_size
                view.resize(240, 120)
                view._update_icon_size()

                assert view.iconSize().width() == view.iconSize().height()
                assert view.iconSize().height() == pytest.approx(font_size * 1.1, abs=1)
                assert view.iconSize().height() <= view.viewport().height()

    def test_apply_theme(self, file_list):
        """Verify that applying theme updates styles and fonts."""
        with (
            patch(
                "MyVideoExplorer.file_list.file_list_view.APP_THEME"
            ) as mock_theme_view,
            patch("MyVideoExplorer.file_list.file_list.APP_THEME") as mock_theme_list,
        ):
            for mock_theme in [mock_theme_view, mock_theme_list]:
                mock_theme.font_family = "Arial"
                mock_theme.font_size = 14
                mock_theme.container_qss.return_value = "container { color: blue; }"
                mock_theme.list_qss.return_value = "list { color: yellow; }"
                mock_theme.label_qss.return_value = "label { color: green; }"
                mock_theme.small_button_qss.return_value = "button { color: red; }"
                mock_theme.help_icon_label_qss.return_value = (
                    "help_icon { color: orange; }"
                )

            file_list.apply_theme()

            assert "container { color: blue; }" in file_list._container.styleSheet()
            assert "list { color: yellow; }" in file_list.file_list_view.styleSheet()
            assert file_list.file_list_view.font().family() == "Arial"
            assert file_list.file_list_view.font().pointSize() == 10
