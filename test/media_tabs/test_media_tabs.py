from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QSplitter, QWidget

from MyVideoExplorer.app.app_builder import AppBuilder
from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.app.app_signals_model import SignalPayload
from MyVideoExplorer.image_list.image_list import ImageList
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info import MediaInfo
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.media_info_tabs.media_info_tabs import MediaInfoTabs
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.theme.theme import APP_THEME


class _SettingsStub(QWidget):
    dirty_changed = Signal(object)

    def build(self) -> QWidget:
        return self


class TestMediaTabs:
    @pytest.fixture
    def media_tabs(self, qtbot):
        mock_log = MagicMock()
        # Mock components to avoid deep build issues
        mock_mi = MagicMock(spec=MediaInfo)
        mock_mi.build.return_value = QWidget()
        mock_il = MagicMock(spec=ImageList)
        mock_il.build.return_value = QWidget()
        mock_settings = MagicMock(spec=Settings)
        mock_settings.build.return_value = QWidget()
        tabs = MediaInfoTabs(mock_log, mock_mi, mock_il, mock_settings, LangEn())

        tabs.build()
        qtbot.addWidget(tabs)
        return tabs

    def test_initialization(self, media_tabs):
        assert media_tabs.tab_container.count() == 4
        assert media_tabs.tab_container.tabText(0) == "media"
        assert media_tabs.tab_container.tabText(1) == "info"
        assert media_tabs.tab_container.tabText(2) == ""
        assert media_tabs.tab_container.tabText(3) == ""
        tab_bar = media_tabs.tab_container.tabBar()
        assert [
            tab_bar.tabText(index)
            for index in range(tab_bar.count())
            if tab_bar.isTabVisible(index) and tab_bar.isTabEnabled(index)
        ] == ["media", "info"]
        assert not tab_bar.isTabVisible(3)
        assert media_tabs.settings_button.toolTip() == "Settings"

    def test_build_returns_lifecycle_owner_widget(self, media_tabs):
        assert media_tabs.build() is media_tabs

    def test_tab_changed_emits_signal(self, media_tabs, qtbot):
        with qtbot.waitSignal(media_tabs.tab_selection_changed) as blocker:
            media_tabs.tab_container.setCurrentIndex(1)
        assert blocker.args[0] is MediaInfoTab.INFO
        assert media_tabs.active_tab_id is MediaInfoTab.INFO

    def test_show_settings_tab(self, media_tabs):
        media_tabs.show_settings_tab()
        assert (
            media_tabs.tab_container.currentWidget()
            is media_tabs._tab_pages[MediaInfoTab.SETTINGS]
        )

    def test_settings_corner_button_selects_settings_page(self, media_tabs):
        media_tabs.settings_button.click()
        assert (
            media_tabs.tab_container.currentWidget()
            is media_tabs._tab_pages[MediaInfoTab.SETTINGS]
        )

    def test_named_navigation_survives_tab_reordering(self, media_tabs):
        media_tabs.tab_container.tabBar().moveTab(0, 1)

        media_tabs.show_tab(MediaInfoTab.INFO)

        assert (
            media_tabs.tab_container.currentWidget()
            is media_tabs._tab_pages[MediaInfoTab.INFO]
        )
        media_tabs.show_tab(MediaInfoTab.MEDIA)
        assert (
            media_tabs.tab_container.currentWidget()
            is media_tabs._tab_pages[MediaInfoTab.MEDIA]
        )
        media_tabs.show_settings_tab()
        assert (
            media_tabs.tab_container.currentWidget()
            is media_tabs._tab_pages[MediaInfoTab.SETTINGS]
        )

    def test_keyboard_navigation_skips_disabled_tabs(self, media_tabs, qtbot):
        media_tabs.show()
        qtbot.waitUntil(media_tabs.isVisible)
        media_tabs.show_tab(MediaInfoTab.INFO)
        media_tabs.tab_container.tabBar().setFocus()

        QTest.keyClick(media_tabs.tab_container.tabBar(), Qt.Key.Key_Right)

        assert (
            media_tabs.tab_container.currentWidget()
            is media_tabs._tab_pages[MediaInfoTab.INFO]
        )

    def test_settings_dirty_signal_updates_button_once_after_repeated_builds(
        self, qtbot
    ):
        settings = _SettingsStub()
        media_info = MagicMock(spec=MediaInfo)
        media_info.build.return_value = QWidget()
        image_list = MagicMock(spec=ImageList)
        image_list.build.return_value = QWidget()
        tabs = MediaInfoTabs(
            MagicMock(),
            media_info,
            image_list,
            cast(Settings, settings),
            LangEn(),
        )
        tabs.build()
        qtbot.addWidget(tabs)

        with patch.object(
            tabs, "_on_settings_dirty_changed", wraps=tabs._on_settings_dirty_changed
        ) as dirty_changed:
            tabs.build()
            tabs.build()
            settings.dirty_changed.emit(
                SignalPayload(data=True, sender="test", name="dirty_changed")
            )

        dirty_changed.assert_called_once_with(True)
        assert (
            tabs.settings_button.text()
            == LangEn().ui.media_info_tabs.tab_settings_dirty
        )

    def test_invalid_and_spacer_indices_do_not_emit_tab_identity(self, media_tabs):
        emitted: list[object] = []
        media_tabs.tab_selection_changed.connect(emitted.append)

        media_tabs._on_tab_index_changed(-1)
        media_tabs._on_tab_index_changed(media_tabs.tab_container.count())
        media_tabs._on_tab_index_changed(media_tabs._spacer_tab_index)

        assert emitted == []
        assert media_tabs.active_tab_id is MediaInfoTab.MEDIA

    def test_spacer_tab_should_remain_non_interactive(self, media_tabs):
        assert media_tabs.tab_container.isTabEnabled(2) is False
        assert media_tabs.tab_container.tabText(2) == ""

    def test_apply_theme(self, media_tabs):
        with patch(
            "MyVideoExplorer.media_info_tabs.media_info_tabs.APP_THEME"
        ) as mock_theme:
            mock_theme.font_family = "Arial"
            mock_theme.font_size = 12
            mock_theme.tabs_qss.return_value = "QTabWidget { color: red; }"

            media_tabs.apply_theme()
            assert media_tabs.tab_container.styleSheet() == "QTabWidget { color: red; }"
            tab_bar = media_tabs.tab_container.tabBar()
            assert tab_bar.styleSheet() == "QTabWidget { color: red; }"
            assert media_tabs.tab_container.font().family() == "Arial"
            assert media_tabs.tab_container.font().pointSize() == 12
            assert tab_bar.font().family() == "Arial"
            assert tab_bar.font().pointSize() == 12
            media_tabs.media_info.apply_theme.assert_called()

    def test_theme_refresh_traverses_visible_wrapper(self, media_tabs):
        with patch.object(media_tabs.media_info, "apply_theme") as apply_theme:
            APP_THEME.refresh_theme(root_widget=media_tabs)

        apply_theme.assert_called_once_with()
        tab_bar = media_tabs.tab_container.tabBar()
        assert media_tabs.tab_container.styleSheet() == APP_THEME.tabs_qss()
        assert tab_bar.styleSheet() == APP_THEME.tabs_qss()
        assert media_tabs.tab_container.font().family() == APP_THEME.font_family
        assert media_tabs.tab_container.font().pointSize() == APP_THEME.font_size
        assert tab_bar.font().family() == APP_THEME.font_family
        assert tab_bar.font().pointSize() == APP_THEME.font_size

    def test_app_builder_composes_the_lifecycle_owner(self, media_tabs, qtbot):
        window = QMainWindow()
        splitter = QSplitter(Qt.Orientation.Horizontal, window)
        window.setCentralWidget(splitter)
        app = cast(QApplication, QApplication.instance())
        builder = AppBuilder(
            cast(
                AppContainer,
                SimpleNamespace(media_info_tabs=media_tabs),
            ),
            app=app,
            window=window,
        )

        right_panel = builder._create_right_panel()
        splitter.addWidget(right_panel)
        qtbot.addWidget(window)
        try:
            window.resize(800, 600)
            window.show()
            qtbot.waitUntil(lambda: media_tabs.tab_container.width() > 0)
            initial_size = media_tabs.tab_container.size()
            window.resize(500, 400)
            qtbot.waitUntil(
                lambda: media_tabs.tab_container.width() < initial_size.width()
            )
            window.resize(1000, 700)
            qtbot.waitUntil(
                lambda: media_tabs.tab_container.width() > initial_size.width()
            )

            assert right_panel is media_tabs
            assert media_tabs.parentWidget() is splitter
            assert media_tabs.tab_container.parentWidget() is media_tabs
        finally:
            media_tabs.setParent(None)

    def test_main_window_close_destroys_composed_tabs(self, qtbot):
        media_info = MagicMock(spec=MediaInfo)
        media_info.build.return_value = QWidget()
        image_list = MagicMock(spec=ImageList)
        image_list.build.return_value = QWidget()
        settings = MagicMock(spec=Settings)
        settings.build.return_value = QWidget()
        tabs = MediaInfoTabs(MagicMock(), media_info, image_list, settings, LangEn())
        tabs.build()

        window = QMainWindow()
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        splitter = QSplitter(Qt.Orientation.Horizontal, window)
        window.setCentralWidget(splitter)
        splitter.addWidget(tabs)

        with qtbot.waitSignal(tabs.destroyed, timeout=1000):
            window.close()
