from __future__ import annotations

from unittest.mock import patch

import pytest

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.widgets.pickers.folder_picker_widget import (
    FolderPickerWidget as FolderPicker,
)


class TestFolderPicker:
    @pytest.fixture
    def folder_picker(self, qtbot):
        picker = FolderPicker()
        qtbot.addWidget(picker)
        return picker

    def test_initialization(self, folder_picker):
        assert folder_picker.selected_folder == ""

    def test_selected_folder_setter_emits_signal(self, folder_picker, qtbot):
        with qtbot.waitSignal(folder_picker.sig_selected_folder) as blocker:
            folder_picker.selected_folder = "/new/path"
        assert folder_picker.selected_folder == "/new/path"
        assert blocker.args[0].data == "/new/path"

    def test_selected_folder_setter_no_duplicates(self, folder_picker, qtbot):
        folder_picker.selected_folder = "/path"
        with qtbot.assertNotEmitted(folder_picker.sig_selected_folder):
            folder_picker.selected_folder = "/path"

    def test_selected_folder_windows_path_should_store_and_emit_normalized_value(
        self, folder_picker, qtbot
    ):
        with qtbot.waitSignal(folder_picker.sig_selected_folder) as blocker:
            folder_picker.selected_folder = r"C:\Media\Movies"

        assert folder_picker.selected_folder == "C:/Media/Movies"
        assert blocker.args[0].data == "C:/Media/Movies"

        with qtbot.assertNotEmitted(folder_picker.sig_selected_folder):
            folder_picker.selected_folder = "C:/Media/Movies"

    def test_select_folder_dialog(self, folder_picker, qtbot):
        with patch("PySide6.QtWidgets.QFileDialog.getExistingDirectory") as mock_dialog:
            mock_dialog.return_value = "/selected/path"
            folder_picker.pick_folder()
            assert folder_picker.selected_folder == "/selected/path"

    def test_select_folder_cancelled(self, folder_picker, qtbot):
        folder_picker.selected_folder = "/initial"
        with patch("PySide6.QtWidgets.QFileDialog.getExistingDirectory") as mock_dialog:
            mock_dialog.return_value = ""
            folder_picker.pick_folder()
            assert folder_picker.selected_folder == "/initial"

    @pytest.mark.parametrize("selected_folder", ["/selected/path", ""])
    def test_pick_button_should_not_remain_checked_after_dialog(
        self, folder_picker, selected_folder
    ):
        with patch("PySide6.QtWidgets.QFileDialog.getExistingDirectory") as mock_dialog:
            mock_dialog.return_value = selected_folder
            folder_picker.pick_button.click()

        assert not folder_picker.pick_button.isCheckable()
        assert not folder_picker.pick_button.isChecked()
        assert folder_picker.selected_folder == selected_folder

    def test_select_folder_dialog_should_use_injected_strings(self, qtbot):
        lang = LangEn()
        lang.ui.widgets.select_folder_tooltip = "Choose directory"
        lang.ui.widgets.select_folder_dialog_title = "Choose a directory"
        picker = FolderPicker(lang=lang)
        qtbot.addWidget(picker)

        assert picker.pick_button.toolTip() == "Choose directory"

        with patch("PySide6.QtWidgets.QFileDialog.getExistingDirectory") as mock_dialog:
            mock_dialog.return_value = ""
            picker.pick_folder()

        mock_dialog.assert_called_once_with(picker, "Choose a directory", dir="")
