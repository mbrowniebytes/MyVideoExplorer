from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.media.settings_media_tab import SettingsMediaTab
from MyVideoExplorer.settings.settings_state import SettingsState


class TestSettingsMediaTabSignals:
    @pytest.fixture
    def settings_media_tab(self, qtbot):
        mock_state = MagicMock(spec=SettingsState)
        mock_state.media_configs = [
            {
                "label": "test",
                "path": "D:/test",
                "icon": "fa6s.folder",
                "media_type": "movie",
            }
        ]
        mock_state.db_enabled.return_value = True
        mock_state.ffmpeg_path = ""

        mock_log_util = MagicMock()
        mock_file_util = MagicMock()

        with patch.object(SettingsMediaTab, "_build_ui", return_value=None):
            tab = SettingsMediaTab(mock_state, mock_log_util, mock_file_util, LangEn())
            tab.reset_save_button = MagicMock()
            tab.folder_nav_layout = MagicMock()
            tab.folder_nav_content = MagicMock()
            tab.db_enabled_dropdown = MagicMock()
            tab.db_enabled_dropdown.currentText.return_value = "Yes"

            qtbot.addWidget(tab)
            return tab

    def test_premature_root_folders_changed_emit(self, settings_media_tab):
        """root_folders_changed must NOT be emitted on config change before save."""
        mock_callback = MagicMock()
        settings_media_tab.root_folders_changed.connect(mock_callback)

        folder_config = settings_media_tab.state.media_configs[0]
        settings_media_tab._on_config_changed(folder_config, "path", "D:/new_test_path")

        assert not mock_callback.called

    def test_save_emits_root_folders_changed(self, settings_media_tab):
        mock_callback = MagicMock()
        settings_media_tab.root_folders_changed.connect(mock_callback)

        settings_media_tab._save_media_settings()

        assert mock_callback.called

    def test_save_media_settings_emits_settings_changed(self, settings_media_tab):
        settings_media_tab._save_media_settings()

        assert settings_media_tab.state.settings_changed.emit.called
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
