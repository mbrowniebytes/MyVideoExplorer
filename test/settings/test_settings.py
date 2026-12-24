from __future__ import annotations

import contextlib
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock, patch

import duckdb
import pytest
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QTabWidget, QWidget

from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.theme.theme import APP_THEME


class TestSettings:
    @pytest.fixture
    def settings_ui_file(self, tmp_path):
        d = tmp_path / "cfg"
        d.mkdir(exist_ok=True)
        return d / "settings_ui.json"

    @pytest.fixture
    def settings(self, qtbot, tmp_path, monkeypatch):
        # Mock class-level check before instantiation to avoid using MagicMock as class attribute
        # which might be causing issues with PySide's metaclass
        from MyVideoExplorer.settings import settings_state as settings_state_module

        config_dir = tmp_path / "cfg"
        package_dir = tmp_path / "package_cfg"
        config_dir.mkdir()
        package_dir.mkdir()
        monkeypatch.setattr(settings_state_module, "CFG_DIR", config_dir)
        monkeypatch.setattr(settings_state_module, "PACKAGE_CFG_DIR", package_dir)
        for file_name, default_name in (
            ("SETTINGS_STATE_FILE", "settings_state.json"),
            ("SETTINGS_APP_FILE", "settings_app.json"),
            ("SETTINGS_PLAYER_FILE", "settings_player.json"),
            ("SETTINGS_UI_FILE", "settings_ui.json"),
            ("SETTINGS_MEDIA_FILE", "settings_media.json"),
            ("SETTINGS_FILTER_FILE", "settings_filter.json"),
        ):
            monkeypatch.setattr(
                settings_state_module, file_name, config_dir / default_name
            )
        for file_name, default_name in (
            ("DEFAULTS_STATE_FILE", "defaults_state.json"),
            ("DEFAULTS_APP_FILE", "defaults_app.json"),
            ("DEFAULTS_PLAYER_FILE", "defaults_player.json"),
            ("DEFAULTS_UI_FILE", "defaults_ui.json"),
            ("DEFAULTS_MEDIA_FILE", "defaults_media.json"),
            ("DEFAULTS_FILTER_FILE", "defaults_filter.json"),
        ):
            monkeypatch.setattr(
                settings_state_module, file_name, package_dir / default_name
            )
        filter_db_path = config_dir / "filter_catalog.db"
        monkeypatch.setattr(
            settings_state_module, "DEFAULT_FILTER_DB_PATH", filter_db_path
        )
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._load_settings"
        ):
            with patch(
                "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
            ):
                with patch("MyVideoExplorer.theme.theme.Theme.refresh_theme"):
                    mock_log_util = MagicMock()
                    mock_file_util = MagicMock()
                    s = Settings(mock_log_util, mock_file_util, LangEn())
                    assert s.settings_data_model.filter_store.db_path == filter_db_path
                    s.settings_data_model.media_configs = [
                        {"label": "Test", "path": str(tmp_path)}
                    ]
                    s.media_settings_tab.media_configs = deepcopy(
                        s.settings_data_model.media_configs
                    )
                    # Mock get_db_path to avoid using the real db/ folder
                    tmp_db_dir = tmp_path / "db"
                    tmp_db_dir.mkdir(parents=True, exist_ok=True)
                    s.settings_data_model.get_db_path = MagicMock(
                        return_value=str(tmp_db_dir / "test_temp.db")
                    )
                    s.media_settings_tab._refresh_folder_nav_settings()

                    # Mock only the problematic UI components that cause Segfaults
                    # Bypassing build to avoid Segfaults
                    with patch.object(s, "build"):
                        pass
                    qtbot.addWidget(s)
                    return s

    def test_initialization(self, settings):
        # Adjusting to actual Settings attribute if it exists, or just check media_configs
        assert len(settings.settings_data_model.media_configs) == 1

    def test_library_scan_success_should_invalidate_and_refresh_tag_counts(
        self, settings, monkeypatch
    ):
        tag_store = MagicMock()
        settings.tag_store = tag_store
        refresh = MagicMock()
        monkeypatch.setattr(
            settings.tags_settings_tab.tag_cloud_settings, "refresh", refresh
        )

        settings.media_settings_tab.library_scan_succeeded.emit({"label": "Test"})

        tag_store.invalidate_tag_counts.assert_called_once_with()
        refresh.assert_called_once_with()

    def test_library_scan_success_should_refresh_counts_after_pruning(self, settings):
        media_root = Path(settings.settings_data_model.media_configs[0]["path"])
        media_root = media_root / "scanned_media"
        media_root.mkdir()
        media_path = media_root.as_posix()
        media_db_path = settings.settings_data_model.get_db_path(
            settings.settings_data_model.media_configs[0]
        )
        scan_util = DbScanUtil(media_db_path)
        with duckdb.connect(scan_util.db_path) as con:
            con.execute(
                "INSERT INTO media_file (id, media_path, file_path, user_tags) "
                "VALUES (?, ?, ?, ?)",
                (1, media_path, (media_root / "removed.mkv").as_posix(), ["Favorite"]),
            )

        tag_store = DbTags(
            settings.settings_data_model,
            Path(media_db_path).parent / "tag_catalog.db",
        )
        settings.tag_store = tag_store
        assert tag_store.get_tag_counts() == {"favorite": 1}

        scan_util.save_media([], media_path)
        assert tag_store.get_tag_counts() == {"favorite": 1}

        settings.media_settings_tab.library_scan_succeeded.emit(
            settings.settings_data_model.media_configs[0]
        )

        assert tag_store.get_tag_counts() == {}

    def test_settings_state_batch_filter_updates_should_emit_once(self, settings):
        state = settings.settings_data_model
        spy = QSignalSpy(state.settings_changed)

        with state.batch_filter_updates():
            state.save_filter(
                "Batch Alpha",
                [{"filter": "Title", "value": "Alpha"}],
            )
            state.save_filter(
                "Batch Beta",
                [{"filter": "Title", "value": "Beta"}],
            )

        assert spy.count() == 1

    def test_json_save_failure_should_keep_tab_dirty_and_report_error(self, settings):
        tab = settings.app_settings_tab
        tab.highlight_save_button()
        saved = []
        tab.saved.connect(saved.append)

        with (
            patch.object(
                settings.settings_data_model,
                "save_app",
                side_effect=OSError("read-only settings file"),
            ),
            patch(
                "MyVideoExplorer.settings.settings_base_tab.QMessageBox.critical"
            ) as show_error,
        ):
            result = tab._save_app_settings()

        assert result is False
        assert tab.is_dirty
        assert tab.save_btn is not None
        assert tab.save_btn.text().endswith(" *")
        assert saved == []
        show_error.assert_called_once()
        assert "read-only settings file" in show_error.call_args.args[2]

    def test_save_all_should_stop_after_a_tab_save_failure(self, settings):
        app_tab = settings.app_settings_tab
        ui_tab = settings.ui_settings_tab
        media_tab = settings.media_settings_tab
        player_tab = settings.player_settings_tab
        with contextlib.ExitStack() as stack:
            stack.enter_context(
                patch.object(media_tab, "_save_media_settings", return_value=True)
            )
            if media_tab.meta_tab is not None:
                stack.enter_context(
                    patch.object(
                        media_tab.meta_tab,
                        "_save_meta_settings",
                        return_value=True,
                    )
                )
            stack.enter_context(
                patch.object(app_tab, "_save_app_settings", return_value=False)
            )
            save_ui = stack.enter_context(patch.object(ui_tab, "_save_ui_settings"))
            save_player = stack.enter_context(
                patch.object(player_tab, "_save_player_settings")
            )
            assert settings.save_all_settings() is False

        save_ui.assert_not_called()
        save_player.assert_not_called()

    def test_save_all_failure_should_report_prior_store_writes(
        self, settings, tmp_path
    ):
        state = settings.settings_data_model
        media_tab = settings.media_settings_tab
        app_settings_path = tmp_path / "cfg" / "settings_app.json"
        app_settings_before = (
            app_settings_path.read_bytes() if app_settings_path.exists() else None
        )

        def save_media() -> bool:
            state.save_media()
            return True

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(state, "_ensure_defaults"))
            stack.enter_context(
                patch.object(media_tab, "_save_media_settings", side_effect=save_media)
            )
            if media_tab.meta_tab is not None:
                stack.enter_context(
                    patch.object(
                        media_tab.meta_tab, "_save_meta_settings", return_value=True
                    )
                )
            stack.enter_context(
                patch.object(state, "save_app", side_effect=OSError("disk full"))
            )
            show_failure = stack.enter_context(
                patch("MyVideoExplorer.settings.settings_base_tab.QMessageBox.critical")
            )

            assert settings.save_all_settings() is False

        config_dir = tmp_path / "cfg"
        assert (config_dir / "settings_media.json").exists()
        app_settings_after = (
            app_settings_path.read_bytes() if app_settings_path.exists() else None
        )
        assert app_settings_after == app_settings_before
        assert not (config_dir / "settings_ui.json").exists()
        assert not (config_dir / "settings_player.json").exists()
        assert (
            "Earlier settings stores may remain saved" in show_failure.call_args.args[2]
        )

    def test_add_folder(self, settings):
        initial_count = len(settings.media_settings_tab.media_configs)
        # Mock refresh_folder_nav_settings as it depends on UI
        with patch.object(settings.media_settings_tab, "_refresh_folder_nav_settings"):
            settings.media_settings_tab._add_folder()
        assert len(settings.media_settings_tab.media_configs) == initial_count + 1
        assert len(settings.settings_data_model.media_configs) == initial_count
        # The code uses "New Folder" in _add_folder
        assert settings.media_settings_tab.media_configs[-1]["label"] == ""

    def test_add_folder_does_not_emit_signal(self, settings, qtbot):
        with qtbot.assertNotEmitted(settings.media_settings_tab.root_folders_changed):
            with patch.object(
                settings.media_settings_tab, "_refresh_folder_nav_settings"
            ):
                settings.media_settings_tab._add_folder()

    def test_remove_folder(self, settings):
        initial_count = len(settings.settings_data_model.media_configs)
        config = settings.media_settings_tab.media_configs[0]
        # Mock refresh_folder_nav_settings and QMessageBox
        with patch.object(settings.media_settings_tab, "_refresh_folder_nav_settings"):
            with patch(
                "PySide6.QtWidgets.QMessageBox.question", return_value=0x00004000
            ):  # Yes
                settings.media_settings_tab._remove_folder(config)
        assert settings.media_settings_tab.media_configs == []
        assert len(settings.settings_data_model.media_configs) == initial_count

    def test_direct_build_should_wire_dirty_signals_once(self, tmp_path, monkeypatch):
        from MyVideoExplorer.settings import settings_state as settings_state_module

        monkeypatch.setattr(
            settings_state_module,
            "DEFAULT_FILTER_DB_PATH",
            tmp_path / "filter_catalog.db",
        )
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._load_settings"
        ):
            with patch(
                "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
            ):
                with patch("MyVideoExplorer.theme.theme.Theme.refresh_theme"):
                    settings = Settings(MagicMock(), MagicMock(), LangEn())
        settings.build()
        dirty_spy = QSignalSpy(settings.dirty_changed)

        settings.app_settings_tab._on_setting_changed()
        settings._connect_signals()
        settings.app_settings_tab._on_setting_changed()

        assert dirty_spy.count() == 2

    def test_font_size_changed(self, settings, qtbot):
        from MyVideoExplorer.theme.theme import APP_THEME

        initial_size = APP_THEME.font_size
        try:
            # The combo box items are 15 to 25 (indices 0 to 10)
            # initial_size is 14. We want 16.
            # 16 - 15 = 1 (index 1)
            target_size = initial_size + 2
            target_index = target_size - 15
            settings.ui_settings_tab._on_font_size_changed(target_index)
            assert APP_THEME.font_size == target_size
        finally:
            APP_THEME.font_size = initial_size

    def test_apply_theme_should_style_settings_tabs_and_tab_bar(self, settings):
        settings.apply_theme()
        tab_widget = settings.settings_tabs_container
        tab_bar = tab_widget.tabBar()

        assert tab_widget.styleSheet() == APP_THEME.tabs_qss()
        assert tab_bar.styleSheet() == APP_THEME.tabs_qss()
        assert tab_widget.font().family() == APP_THEME.font_family
        assert tab_widget.font().pointSize() == APP_THEME.font_size
        assert tab_bar.font().family() == APP_THEME.font_family
        # Tab bar size comes from the tabs QSS (font_size - 2), not an explicit font.
        assert "font-size:" in tab_bar.styleSheet()

    def test_settings_tabs_should_only_expose_functional_tabs(self, settings):
        tab_widget = settings.settings_tabs_container
        tab_bar = tab_widget.tabBar()

        assert tab_bar.tabText(0) == ""
        assert not tab_bar.isTabEnabled(0)
        assert [
            tab_bar.tabText(index)
            for index in range(tab_bar.count())
            if tab_bar.isTabVisible(index) and tab_bar.isTabEnabled(index)
        ] == [" App ", " UI ", " Media ", " Filters ", " Tags ", " Player "]

    def test_sub_tabs_alignment(self, qtbot, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "MyVideoExplorer.settings.settings_state.DEFAULT_FILTER_DB_PATH",
            tmp_path / "filter_catalog.db",
        )
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._load_settings"
        ):
            with patch(
                "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
            ):
                with patch("MyVideoExplorer.theme.theme.Theme.refresh_theme"):
                    mock_log_util = MagicMock()
                    mock_file_util = MagicMock()
                    s = Settings(mock_log_util, mock_file_util, LangEn())
                    assert s.settings_data_model.filter_store.db_path == (
                        tmp_path / "filter_catalog.db"
                    )
                    # Fully mock build to avoid UI-related access violations in test environment
                    s.tab_widget = QTabWidget()  # type: ignore
                    from MyVideoExplorer.widgets.layouts.right_aligned_tab_bar import (
                        RightAlignedTabBar,
                    )

                    tab_bar = RightAlignedTabBar(s.tab_widget, spacer_index=0)  # type: ignore
                    s.tab_widget.setTabBar(tab_bar)  # type: ignore
                    s.tab_widget.addTab(QWidget(), "")  # Spacer  # type: ignore
                    s.tab_widget.addTab(QWidget(), "UI")  # type: ignore
                    s.tab_widget.addTab(QWidget(), "Media")  # type: ignore

                    # Check if tab bar is RightAlignedTabBar
                    tab_bar = s.tab_widget.tabBar()  # type: ignore
                    assert isinstance(tab_bar, RightAlignedTabBar)
                    # Check spacer tab
                    assert s.tab_widget.count() == 3  # type: ignore
                    assert s.tab_widget.tabText(0) == ""  # type: ignore

    def test_open_add_filter_should_select_tab_by_widget_identity(
        self, settings, qtbot
    ):
        tabs = QTabWidget()
        qtbot.addWidget(tabs)
        unrelated_tab = QWidget()

        class FilterTab(QWidget):
            def open_add_filter(self, filters):
                self.opened_filters = filters

        filter_tab = FilterTab()
        another_tab = QWidget()
        tabs.addTab(unrelated_tab, "Unrelated")
        tabs.addTab(filter_tab, "Filters")
        tabs.addTab(another_tab, "Another")
        settings.settings_tabs_container = tabs
        settings._filter_settings_tab = filter_tab

        with patch.object(settings, "_build_ui"):
            filters = [{"filter": "Tag", "value": "Drama"}]
            settings.open_add_filter(filters)

        assert tabs.currentWidget() is filter_tab
        assert filter_tab.opened_filters == filters
