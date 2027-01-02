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

        with patch(
            "MyVideoExplorer.settings.media.settings_media_tab.QTimer.singleShot"
        ):
            settings_media_tab._on_config_changed(media_config, "label", "Edited")
            settings_media_tab._on_config_changed(media_config, "label", "Edited Again")

        assert media_config["label"] == "Edited Again"
        assert media_config["_previous_label"] == "Original"

    def test_add_folder_should_apply_existing_section_changes_before_refresh(
        self, settings_media_tab
    ):
        media_config = settings_media_tab.media_configs[0]
        section = MagicMock()
        section._scan_active = False
        section.worker = None
        section._stats_worker = None

        def apply_changes():
            media_config["label"] = "updated"
            settings_media_tab._on_config_changed(media_config, "label", "updated")

        section.apply_changes.side_effect = apply_changes
        settings_media_tab.folder_nav_content.findChildren.return_value = [section]

        with (
            patch.object(settings_media_tab, "_refresh_folder_nav_settings"),
            patch.object(settings_media_tab, "refresh_scan_targets"),
            patch(
                "MyVideoExplorer.settings.media.settings_media_tab.QTimer.singleShot"
            ),
        ):
            settings_media_tab._add_folder()

        section.apply_changes.assert_called_once_with()
        assert media_config["label"] == "updated"
        assert len(settings_media_tab.media_configs) == 2

    def test_refresh_folder_nav_settings_should_preserve_config_order_until_save(
        self, settings_media_tab
    ):
        settings_media_tab.media_configs = [
            {"label": "zebra"},
            {"label": "beta"},
            {"label": "Alpha"},
            {"label": ""},
        ]
        settings_media_tab.folder_nav_layout.rowCount.return_value = 0

        with (
            patch.object(
                settings_media_tab, "_has_running_media_scans", return_value=False
            ),
            patch.object(settings_media_tab, "_refresh_scan_all_button_state"),
            patch.object(settings_media_tab, "_on_media_scan_state_changed"),
            patch(
                "MyVideoExplorer.settings.media.settings_media_tab.SettingsMediaFolderBrowserSection"
            ),
        ):
            settings_media_tab._refresh_folder_nav_settings()

        assert [config["label"] for config in settings_media_tab.media_configs] == [
            "zebra",
            "beta",
            "Alpha",
            "",
        ]

    def test_label_change_should_preserve_media_config_order_until_save(
        self, settings_media_tab
    ):
        zulu_config = {"label": "Zulu"}
        alpha_config = {"label": "Alpha"}
        settings_media_tab.media_configs = [zulu_config, alpha_config]
        settings_media_tab.folder_nav_content = MagicMock()
        settings_media_tab.folder_nav_content.findChildren.return_value = []

        with (
            patch.object(settings_media_tab, "_on_setting_changed"),
            patch(
                "MyVideoExplorer.settings.media.settings_media_tab.QTimer.singleShot"
            ) as single_shot,
        ):
            settings_media_tab._on_config_changed(zulu_config, "label", "Beta")

        assert [config["label"] for config in settings_media_tab.media_configs] == [
            "Beta",
            "Alpha",
        ]
        assert zulu_config["_previous_label"] == "Zulu"
        single_shot.assert_not_called()

    def test_save_should_sort_media_configs_by_name(self, settings_media_tab):
        settings_media_tab.media_configs = [
            {"label": "Zulu", "path": ""},
            {"label": "Alpha", "path": ""},
            {"label": "", "path": ""},
        ]
        settings_media_tab.state.validate_media_configs.return_value = []

        def save_with_feedback(save_action):
            save_action()
            return True

        with (
            patch.object(
                settings_media_tab,
                "_save_with_feedback",
                side_effect=save_with_feedback,
            ),
            patch.object(settings_media_tab, "_refresh_folder_nav_settings") as refresh,
            patch.object(settings_media_tab, "refresh_scan_targets"),
            patch.object(settings_media_tab, "_get_valid_media_paths", return_value=[]),
            patch.object(settings_media_tab, "_update_db_tooltip"),
        ):
            assert settings_media_tab._save_media_settings()

        assert [config["label"] for config in settings_media_tab.media_configs] == [
            "Alpha",
            "Zulu",
            "",
        ]
        assert [
            config["label"] for config in settings_media_tab.state.media_configs
        ] == [
            "Alpha",
            "Zulu",
            "",
        ]
        refresh.assert_called_once_with()

    def test_failed_save_should_preserve_media_config_order(self, settings_media_tab):
        settings_media_tab.media_configs = [
            {"label": "Zulu", "path": ""},
            {"label": "Alpha", "path": ""},
        ]
        settings_media_tab.state.validate_media_configs.return_value = []

        with patch.object(
            settings_media_tab, "_save_with_feedback", return_value=False
        ):
            assert not settings_media_tab._save_media_settings()

        assert [config["label"] for config in settings_media_tab.media_configs] == [
            "Zulu",
            "Alpha",
        ]

    def test_click_new_folder_label_should_scroll_new_section_into_view(
        self, settings_media_tab
    ):
        new_config = {"label": ""}
        section = MagicMock()
        section.media_config = new_config
        settings_media_tab.folder_nav_content.findChildren.return_value = [section]
        settings_media_tab.folder_scroll_area = MagicMock()

        settings_media_tab._click_new_folder_label(new_config)

        settings_media_tab.folder_scroll_area.ensureWidgetVisible.assert_called_once_with(
            section
        )
        section.label_edit.setFocus.assert_called_once_with()
        section.label_edit.selectAll.assert_called_once_with()
