from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.media.settings_media_tab import SettingsMediaTab


class TestMediaSettingsSignals:
    @pytest.fixture
    def settings_media_tab(self, qtbot):
        mock_state = MagicMock()
        mock_state.ffmpeg_path = ""
        mock_log_util = MagicMock()
        mock_file_util = MagicMock()

        with patch.object(SettingsMediaTab, "_build_ui", return_value=None):
            tab = SettingsMediaTab(mock_state, mock_log_util, mock_file_util, LangEn())
            tab.reset_save_button = MagicMock()
            tab.folder_nav_layout = MagicMock()
            tab.folder_nav_content = MagicMock()

            # Setup mock dropdown
            tab.db_enabled_dropdown = MagicMock()
            tab.db_enabled_dropdown.currentText.return_value = "Yes"

            qtbot.addWidget(tab)
            return tab

    def test_save_media_settings_emits_settings_changed(self, settings_media_tab):
        """Verify that _save_media_settings emits settings_changed signal on state."""

        # When save_media_settings is called, it should call state.settings_changed.emit
        settings_media_tab._save_media_settings()

        # Check if settings_changed was emitted
        assert settings_media_tab.state.settings_changed.emit.called

        # Verify the payload
        args = settings_media_tab.state.settings_changed.emit.call_args[0][0]
        assert isinstance(args, SignalPayload)
        assert args.name == "Media Settings Saved"

    def test_label_edit_should_preserve_original_database_identity(
        self, settings_media_tab
    ):
        media_config = {"label": "Original", "path": "D:/media"}

        settings_media_tab._on_config_changed(media_config, "label", "Edited")
        settings_media_tab._on_config_changed(media_config, "label", "Edited Again")

        assert media_config["label"] == "Edited Again"
        assert media_config["_previous_label"] == "Original"
