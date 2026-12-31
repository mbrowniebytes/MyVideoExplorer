from __future__ import annotations

from unittest.mock import MagicMock

from PySide6.QtWidgets import QLineEdit

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.filters.settings_filter_groups_dialog import (
    SettingsFilterGroupsDialog,
)
from MyVideoExplorer.settings.settings_state import SettingsState


def test_group_rename_should_follow_stable_id_after_sorted_rows_change(qtbot):
    alpha = {"group_id": 1, "name": "Alpha", "is_system": False, "filter_count": 0}
    beta = {"group_id": 2, "name": "Beta", "is_system": False, "filter_count": 0}
    added = {
        "group_id": 3,
        "name": "Aardvark",
        "is_system": False,
        "filter_count": 0,
    }
    state = MagicMock(spec=SettingsState)
    state.list_filter_groups.return_value = [alpha, beta]
    dialog = SettingsFilterGroupsDialog(state, MagicMock(), LangEn())
    qtbot.addWidget(dialog)

    dialog._start_inline_edit(1)
    edit_widget = dialog._table.cellWidget(1, dialog.COL_NAME)
    assert edit_widget is not None
    name_edit = edit_widget.findChild(QLineEdit)
    assert name_edit is not None
    name_edit.setText("Renamed Beta")
    state.list_filter_groups.return_value = [alpha, added, beta]

    dialog._commit_inline_edit()

    state.rename_filter_group.assert_called_once_with(2, "Renamed Beta")


def test_group_rename_empty_name_shows_validation_outline(qtbot, monkeypatch):
    group = {"group_id": 1, "name": "Movies", "is_system": False, "filter_count": 0}
    state = MagicMock(spec=SettingsState)
    state.list_filter_groups.return_value = [group]
    dialog = SettingsFilterGroupsDialog(state, MagicMock(), LangEn())
    qtbot.addWidget(dialog)
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_groups_dialog.QMessageBox.warning",
        lambda *args, **kwargs: None,
    )

    dialog._start_inline_edit(0)
    edit_widget = dialog._table.cellWidget(0, dialog.COL_NAME)
    assert edit_widget is not None
    name_edit = edit_widget.findChild(QLineEdit)
    assert name_edit is not None
    name_edit.clear()

    dialog._commit_inline_edit()

    assert name_edit.property("validation_error") is True
    state.rename_filter_group.assert_not_called()
