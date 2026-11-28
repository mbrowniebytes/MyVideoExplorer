from __future__ import annotations

from unittest.mock import MagicMock, patch

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings import Settings


def test_save_media_settings_calls_state_save_media(qtbot, tmp_path, monkeypatch):
    mock_log_util = MagicMock()
    mock_file_util = MagicMock()
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.DEFAULT_FILTER_DB_PATH",
        tmp_path / "filter_catalog.db",
    )

    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            # Mock save_media in SettingsState
            with patch(
                "MyVideoExplorer.settings.settings_state.SettingsState.save_media"
            ) as mock_save:
                s = Settings(mock_log_util, mock_file_util, LangEn())

                # Mock UI interaction to avoid segfaults/errors
                s.media_settings_tab.db_enabled_dropdown = MagicMock()
                s.media_settings_tab.db_enabled_dropdown.currentText.return_value = (
                    "Yes"
                )

                s.media_settings_tab._save_media_settings()

                mock_save.assert_called_once()
