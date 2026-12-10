from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont, QResizeEvent, Qt
from PySide6.QtWidgets import QTabBar, QTabWidget, QToolButton, QVBoxLayout, QWidget

from MyVideoExplorer.image_list.image_list import ImageList
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info import MediaInfo
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.layouts.right_aligned_tab_bar import RightAlignedTabBar


class MediaInfoTabs(QWidget, ThemableMixin):
    """Widget container managing the tabbed interface for media, metadata, and settings."""

    tab_selection_changed = Signal(object)

    def __init__(
        self,
        log_util: LogUtil,
        media_info: MediaInfo,
        image_list: ImageList,
        settings: Settings,
        lang: LangEn,
    ) -> None:
        super().__init__()
        self.log_util = log_util
        self.lang = lang
        self.folder_path: str | None = None
        self.active_tab_id = MediaInfoTab.MEDIA
        self._tab_pages: dict[MediaInfoTab, QWidget] = {}
        self._spacer_tab_index = -1
        self._signals_connected: bool = False

        # Components
        self.tab_container = QTabWidget(self)
        self.tab_container.setTabBar(RightAlignedTabBar(self.tab_container))
        # Corner button for settings (will be placed at top-right)
        # Parent to the tab widget so the corner placement remains correct when maximized
        self.settings_button = QToolButton(self.tab_container)
        self.settings_button.setText(self.lang.ui.media_info_tabs.tab_settings)
        self.settings_button.setToolTip(self.lang.ui.media_info_tabs.settings_tooltip)
        self.settings_button.setAutoRaise(True)
        self.settings_button.clicked.connect(self.show_settings_tab)

        self.media_info = media_info
        self.image_list = image_list
        self.settings = settings

        # Layout setup for MediaInfoTabs itself
        layout = QVBoxLayout(self)
        layout.addWidget(self.tab_container)

    def build(self) -> MediaInfoTabs:
        """Initialize and return the widget that owns the visible tab workspace."""
        self._initialize_tabs(self.settings)
        self._connect_signals()

        self._apply_tab_theme()
        return self

    def _initialize_tabs(self, settings: Settings) -> None:
        if self._tab_pages:
            return

        self.tab_container.setTabPosition(QTabWidget.TabPosition.North)

        # Add content tabs
        self._add_content_tab(
            MediaInfoTab.MEDIA,
            self.image_list.build(),
            self.lang.ui.media_info_tabs.tab_media,
        )
        self._add_content_tab(
            MediaInfoTab.INFO,
            self.media_info.build(),
            self.lang.ui.media_info_tabs.tab_info,
        )
        # Add spacer so the content tabs keep their tab-like sizing
        self._add_spacer_tab()
        # Add settings tab (content) and expose a corner widget for the gear
        self._add_settings_tab(settings)

        # Hide the settings tab's own tab label/buttons and place the corner button
        bar = self.tab_container.tabBar()
        # Remove text and buttons from the settings tab so only the corner widget is visible
        settings_index = self.tab_container.indexOf(
            self._tab_pages[MediaInfoTab.SETTINGS]
        )
        bar.setTabText(settings_index, "")
        bar.setTabEnabled(settings_index, False)
        bar.setTabVisible(settings_index, False)
        bar.setTabButton(settings_index, QTabBar.ButtonPosition.LeftSide, None)
        bar.setTabButton(settings_index, QTabBar.ButtonPosition.RightSide, None)

        # Place the settings button at the top-right corner of the tab widget
        self.tab_container.setCornerWidget(
            self.settings_button, Qt.Corner.TopRightCorner
        )

    def _add_content_tab(
        self, tab_id: MediaInfoTab, widget: QWidget, label: str
    ) -> int:
        """Wraps a widget in a layout-managed container and adds it as a tab."""
        tab_page = QWidget(self.tab_container)
        layout = QVBoxLayout(tab_page)
        layout.addWidget(widget)
        tab_index = self.tab_container.addTab(tab_page, label)
        self._tab_pages[tab_id] = tab_page
        return tab_index

    def _add_spacer_tab(self) -> None:
        """Adds a non-functional spacer tab to push following tabs to the right."""
        spacer = QWidget(self)
        # Spacer is a placeholder tab; keep default size policy so it doesn't force the window to expand
        spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._spacer_tab_index = self.tab_container.addTab(spacer, "")

        # Ensure buttons are removed from the tab bar for this index
        bar = self.tab_container.tabBar()
        if isinstance(bar, RightAlignedTabBar):
            bar.setSpacerIndex(self._spacer_tab_index)
        else:
            self.tab_container.setTabEnabled(self._spacer_tab_index, False)
        bar.setTabButton(self._spacer_tab_index, QTabBar.ButtonPosition.LeftSide, None)
        bar.setTabButton(self._spacer_tab_index, QTabBar.ButtonPosition.RightSide, None)

    def _add_settings_tab(self, settings: Settings) -> None:
        # Add the settings page as a tab, but the visible access will be via corner widget
        self._add_content_tab(
            MediaInfoTab.SETTINGS,
            settings.build(),
            self.lang.ui.media_info_tabs.tab_settings,
        )
        settings.dirty_changed.connect(
            lambda p: self._on_settings_dirty_changed(p.data)
        )

    def _on_settings_dirty_changed(self, is_dirty: bool) -> None:
        label = (
            self.lang.ui.media_info_tabs.tab_settings_dirty
            if is_dirty
            else self.lang.ui.media_info_tabs.tab_settings
        )
        self.settings_button.setText(label)

    def show_settings_tab(self) -> None:
        self.show_tab(MediaInfoTab.SETTINGS)

    def show_tab(self, tab_id: MediaInfoTab) -> None:
        """Select a page by its stable identity rather than its tab-bar position."""
        page = self._tab_pages.get(tab_id)
        if page is None:
            return
        tab_index = self.tab_container.indexOf(page)
        if tab_index >= 0:
            self.tab_container.setCurrentIndex(tab_index)

    def _connect_signals(self) -> None:
        if self._signals_connected:
            return
        self.tab_container.currentChanged.connect(self._on_tab_index_changed)
        self._signals_connected = True

    def _on_tab_index_changed(self, index: int) -> None:
        if index < 0 or index >= self.tab_container.count():
            return

        current_page = self.tab_container.widget(index)
        tab_id = next(
            (
                candidate_id
                for candidate_id, page in self._tab_pages.items()
                if page is current_page
            ),
            None,
        )
        if tab_id is None or tab_id == self.active_tab_id:
            return

        self.active_tab_id = tab_id
        self.tab_selection_changed.emit(tab_id)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.tab_container.tabBar().update()

    def set_folder_path(self, folder_path: str) -> None:
        self.folder_path = folder_path

    def apply_theme(self) -> None:
        super().apply_theme()
        self._apply_tab_theme()

        if self.media_info:
            self.media_info.apply_theme()

    def _apply_tab_theme(self) -> None:
        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        tabs_qss = APP_THEME.tabs_qss()
        self.tab_container.setFont(font)
        self.tab_container.setStyleSheet(tabs_qss)

        tab_bar = self.tab_container.tabBar()
        tab_bar.setFont(font)
        tab_bar.setStyleSheet(tabs_qss)
