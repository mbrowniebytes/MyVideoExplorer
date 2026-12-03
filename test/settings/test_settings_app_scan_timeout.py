from __future__ import annotations

from unittest.mock import MagicMock

from PySide6.QtWidgets import QLabel

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_app_tab import SettingsAppTab


def test_scan_media_timeout_options_update_and_save_state(qtbot):
    state = MagicMock()
    state.scan_media_timeout_seconds = 120
    tab = SettingsAppTab(state, MagicMock(), LangEn())
    qtbot.addWidget(tab)

    assert [
        tab.scan_media_timeout_combo.itemText(index)
        for index in range(tab.scan_media_timeout_combo.count())
    ] == ["30s", "60s", "120s", "300s", "600s"]

    tab.scan_media_timeout_combo.setCurrentIndex(
        tab.scan_media_timeout_combo.findData(300)
    )
    assert state.scan_media_timeout_seconds == 300

    tab._save_app_settings()
    state.save_app.assert_called_once_with()
    assert state.scan_media_timeout_seconds == 300


def test_scan_media_timeout_defaults_when_unsupported(qtbot):
    state = MagicMock()
    state.scan_media_timeout_seconds = 45
    tab = SettingsAppTab(state, MagicMock(), LangEn())
    qtbot.addWidget(tab)

    assert tab.scan_media_timeout_combo.currentData() == 120


def test_app_group_row_labels_use_the_same_font_size(qtbot):
    state = MagicMock()
    tab = SettingsAppTab(state, MagicMock(), LangEn())
    qtbot.addWidget(tab)

    labels = {
        label.text(): label
        for label in tab.findChildren(QLabel)
        if label.text()
        in {
            LangEn().ui.settings.app.on_app_launch,
            LangEn().ui.settings.app.media_group,
            LangEn().ui.settings.app.app_group,
        }
    }

    assert set(labels) == {
        LangEn().ui.settings.app.on_app_launch,
        LangEn().ui.settings.app.media_group,
        LangEn().ui.settings.app.app_group,
    }
    font_signature = {
        (
            label.font().family(),
            label.font().pointSize(),
            label.font().pixelSize(),
            label.font().weight(),
        )
        for label in labels.values()
    }
    assert len(font_signature) == 1
