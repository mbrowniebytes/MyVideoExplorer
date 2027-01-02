from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QTabBar, QTabWidget, QVBoxLayout, QWidget

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.compare.compare_tab import CompareTab
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.filters.settings_filter_tab import SettingsFilterTab
from MyVideoExplorer.settings.media.settings_media_tab import SettingsMediaTab
from MyVideoExplorer.settings.settings_app_tab import SettingsAppTab
from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.settings.settings_player_tab import SettingsPlayerTab
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.settings.settings_tags import SettingsTagsTab
from MyVideoExplorer.settings.settings_ui_tab import SettingsUITab
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    interrupt_background_workers,
)
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.layouts.right_aligned_tab_bar import RightAlignedTabBar


class Settings(QWidget, ThemableMixin):
    """Container widget for application settings, managing tabs and state persistence."""

    dirty_changed = Signal(object)

    def __init__(
        self,
        log_util: LogUtil,
        file_util: FileUtil,
        lang: LangEn,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        super().__init__()
        self.log_util = log_util
        self.file_util = file_util
        self.lang = lang
        self.db_service = db_service or MediaDatabaseService(self.file_util.path_utils)

        # Data Model (State Management)
        self.settings_data_model = SettingsState(
            self.log_util, db_service=self.db_service
        )
        self._tag_store: DbTags | None = None

        # View Components (Settings Tabs) - Initialized in _build_ui
        self.managed_tabs: list[SettingsBaseTab] = []
        self._app_settings_tab: SettingsAppTab | None = None
        self._ui_settings_tab: SettingsUITab | None = None
        self._media_settings_tab: SettingsMediaTab | None = None
        self._filter_settings_tab: SettingsFilterTab | None = None
        self._tags_settings_tab: SettingsTagsTab | None = None
        self._player_settings_tab: SettingsPlayerTab | None = None
        self._compare_tab: CompareTab | None = None
        self._signals_connected = False

    @property
    def app_settings_tab(self) -> SettingsAppTab:
        if self._app_settings_tab is None:
            self._ensure_built()
        assert self._app_settings_tab is not None
        return self._app_settings_tab

    @property
    def ui_settings_tab(self) -> SettingsUITab:
        if self._ui_settings_tab is None:
            self._ensure_built()
        assert self._ui_settings_tab is not None
        return self._ui_settings_tab

    @property
    def media_settings_tab(self) -> SettingsMediaTab:
        if self._media_settings_tab is None:
            self._ensure_built()
        assert self._media_settings_tab is not None
        return self._media_settings_tab

    @property
    def filter_settings_tab(self) -> SettingsFilterTab:
        if self._filter_settings_tab is None:
            self._ensure_built()
        assert self._filter_settings_tab is not None
        return self._filter_settings_tab

    @property
    def tags_settings_tab(self) -> SettingsTagsTab:
        if self._tags_settings_tab is None:
            self._ensure_built()
        assert self._tags_settings_tab is not None
        return self._tags_settings_tab

    @property
    def player_settings_tab(self) -> SettingsPlayerTab:
        if self._player_settings_tab is None:
            self._ensure_built()
        assert self._player_settings_tab is not None
        return self._player_settings_tab

    def _ensure_built(self) -> None:
        self._build_ui()
        self._connect_signals()

    @property
    def tag_store(self) -> DbTags | None:
        return self._tag_store

    @tag_store.setter
    def tag_store(self, value: DbTags | None) -> None:
        self._tag_store = value
        if self._tags_settings_tab is not None:
            self._tags_settings_tab.tag_store = value
            if hasattr(self._tags_settings_tab, "tag_cloud_settings"):
                self._tags_settings_tab.tag_cloud_settings.tag_store = value
                self._tags_settings_tab.tag_cloud_settings.refresh()
        if self._filter_settings_tab is not None:
            self._filter_settings_tab.tag_store = value

    def _resolve_local_db_path(self) -> Path:
        """Resolve the local database path from the first available media config.

        Returns:
            Path to the local database file.
        """
        for config in self.settings_data_model.media_configs:
            db_path = self.settings_data_model.get_db_path(config)
            if Path(db_path).exists():
                return Path(db_path)
        # Fallback: use the first config's DB path even if it doesn't exist yet
        if self.settings_data_model.media_configs:
            return Path(
                self.settings_data_model.get_db_path(
                    self.settings_data_model.media_configs[0]
                )
            )
        return Path("db/media_media.db")

    def _build_ui(self) -> None:
        """Constructs the settings UI layout and registers tabs."""
        if self.layout() is not None:
            return

        # Initialize tabs if not already done
        if not self.managed_tabs:
            self._app_settings_tab = SettingsAppTab(
                self.settings_data_model, self.log_util, self.lang, parent=self
            )
            self._ui_settings_tab = SettingsUITab(
                self.settings_data_model,
                self.log_util,
                self.file_util,
                self.lang,
                parent=self,
            )
            self._media_settings_tab = SettingsMediaTab(
                self.settings_data_model,
                self.log_util,
                self.file_util,
                self.lang,
                parent=self,
                db_service=self.db_service,
            )
            self._filter_settings_tab = SettingsFilterTab(
                self.settings_data_model,
                self.log_util,
                self.lang,
                tag_store=self.tag_store,
                parent=self,
            )
            self._media_settings_tab.library_scan_succeeded.connect(
                self._filter_settings_tab.validate_manual_items_after_scan
            )
            self._media_settings_tab.library_scan_succeeded.connect(
                self._on_library_scan_succeeded
            )
            self._tags_settings_tab = SettingsTagsTab(
                self.settings_data_model,
                self.log_util,
                self.lang,
                tag_store=self.tag_store,
                parent=self,
            )
            self._player_settings_tab = SettingsPlayerTab(
                self.settings_data_model, self.log_util, self.lang, parent=self
            )

            # Create CompareTab with the settings state
            self._compare_tab = CompareTab(
                self.settings_data_model,
                self.log_util,
                self.file_util,
                self.lang,
                parent=self,
            )
            self._media_settings_tab.set_compare_tab(self._compare_tab)

            # Group tabs for centralized management (DRY principle)
            self.managed_tabs = [
                self._app_settings_tab,
                self._ui_settings_tab,
                self._media_settings_tab,
                self._filter_settings_tab,
                self._tags_settings_tab,
                self._player_settings_tab,
            ]

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.settings_tabs_container = QTabWidget(self)
        tab_bar = RightAlignedTabBar(self.settings_tabs_container, spacer_index=0)
        self.settings_tabs_container.setTabBar(tab_bar)
        self.settings_tabs_container.setTabPosition(QTabWidget.TabPosition.North)

        # Add invisible spacer tab to push functional tabs right
        self._add_spacer_tab(self.settings_tabs_container, tab_bar)

        # Register settings tabs with consistent labels
        tab_labels = ["App", "UI", "Media", "Filters", "Tags", "Player"]
        for tab_widget, label in zip(self.managed_tabs, tab_labels):
            self.settings_tabs_container.addTab(tab_widget, f" {label} ")

        # Default to first functional tab (index 1)
        if self.settings_tabs_container.count() > 1:
            self.settings_tabs_container.setCurrentIndex(1)

        main_layout.addWidget(self.settings_tabs_container)

        self.apply_theme()

    def _add_spacer_tab(
        self, tab_widget: QTabWidget, tab_bar: RightAlignedTabBar
    ) -> None:
        """Adds a disabled spacer tab to align other tabs to the right."""
        spacer = QWidget(self)
        spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        spacer_index = tab_widget.addTab(spacer, "")
        tab_bar.setSpacerIndex(spacer_index)
        tab_bar.setTabButton(0, QTabBar.ButtonPosition.LeftSide, None)
        tab_bar.setTabButton(0, QTabBar.ButtonPosition.RightSide, None)

    def _connect_signals(self) -> None:
        """Wires up signals between tabs, state, and the container."""
        if self._signals_connected:
            return
        self.settings_data_model.settings_changed.connect(lambda p: self.apply_theme())

        for tab in self.managed_tabs:
            # Use default argument to capture current loop variable correctly
            tab.changed.connect(lambda _, t=tab: self._mark_tab_dirty(t))
            tab.saved.connect(self._check_all_tabs_saved)
        self._signals_connected = True

    def _on_library_scan_succeeded(self, _media_config: dict) -> None:
        """Refresh cached tag usage after a media scan has committed."""
        if self._tag_store is not None:
            self._tag_store.invalidate_tag_counts()
        if self._tags_settings_tab is not None:
            self._tags_settings_tab.tag_cloud_settings.refresh()

    def _mark_tab_dirty(self, tab: SettingsBaseTab) -> None:
        """Marks a specific tab as dirty and notifies the container."""
        tab.highlight_save_button()
        self.dirty_changed.emit(
            SignalPayload(
                data=True,
                sender=self.__class__.__name__,
                name="Dirty Changed",
                description="Settings tab state changed to dirty.",
                flow=SignalFlow.COMPONENT_INTERACTION,
            )
        )

    def _check_all_tabs_saved(self) -> None:
        """Checks if all tabs are clean. Emits False if no dirty tabs remain."""
        is_dirty = False
        for t in self.managed_tabs:
            if t.is_dirty:
                is_dirty = True
                break

        if not is_dirty:
            self.dirty_changed.emit(
                SignalPayload(
                    data=False,
                    sender=self.__class__.__name__,
                    name="Dirty Changed",
                    description="Settings tab state changed to clean.",
                    flow=SignalFlow.COMPONENT_INTERACTION,
                )
            )

    def save_all_settings(self) -> bool:
        """Persists settings from all tabs and resets dirty states."""
        self._ensure_built()
        assert self._app_settings_tab is not None
        assert self._ui_settings_tab is not None
        assert self._media_settings_tab is not None
        assert self._player_settings_tab is not None

        save_tabs = [
            self._media_settings_tab,
            self._app_settings_tab,
            self._ui_settings_tab,
            self._player_settings_tab,
        ]
        if self._media_settings_tab.meta_tab is not None:
            save_tabs.append(self._media_settings_tab.meta_tab)
        for tab in save_tabs:
            tab._save_all_in_progress = True

        try:
            if not self._media_settings_tab._save_media_settings():
                return False
            if (
                self._media_settings_tab.meta_tab is not None
                and not self._media_settings_tab.meta_tab._save_meta_settings()
            ):
                return False
            if not self._app_settings_tab._save_app_settings():
                return False
            if not self._ui_settings_tab._save_ui_settings():
                return False
            if not self._player_settings_tab._save_player_settings():
                return False
            try:
                self.settings_data_model.save_settings()
            except Exception as error:  # noqa: BLE001 - surface failure to user in UI
                self._app_settings_tab._show_save_failure(error)
                for tab in self.managed_tabs:
                    tab.highlight_save_button()
                return False

            for tab in self.managed_tabs:
                if hasattr(tab, "reset_save_button"):
                    tab.reset_save_button()

            self.log_util.info("All Settings saved")
            self._check_all_tabs_saved()
            return True
        finally:
            for tab in save_tabs:
                tab._save_all_in_progress = False

    def open_add_filter(self, filters: list[FilterCriterion]) -> None:
        """Open the filter editor without exposing the settings tab layout."""
        self._ensure_built()
        assert self._filter_settings_tab is not None
        self.settings_tabs_container.setCurrentWidget(self._filter_settings_tab)
        self._filter_settings_tab.open_add_filter(filters)

    def apply_theme(self) -> None:
        """Applies current theme to the settings container and all managed tabs."""
        super().apply_theme()

        if self.layout() is None:
            return

        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self.setFont(font)

        for tab in self.managed_tabs:
            tab.apply_theme()

        self.setStyleSheet(APP_THEME.app_qss())
        tabs_qss = APP_THEME.tabs_qss()
        self.settings_tabs_container.setFont(font)
        self.settings_tabs_container.setStyleSheet(tabs_qss)

        tab_bar = self.settings_tabs_container.tabBar()
        tab_bar.setStyleSheet(tabs_qss)

        # remove border around tab pane
        # qss pane border did not affect
        self.settings_tabs_container.setDocumentMode(True)

    def build(self) -> QWidget:
        """Ensures UI is constructed and returns the widget"""
        self._ensure_built()
        return self

    def closeEvent(self, event) -> None:
        interrupt_background_workers()
        super().closeEvent(event)

    # --- Data Model Delegation ---
    def get_media_configs(self):
        return self.settings_data_model.media_configs

    def set_media_configs(self, value):
        self.settings_data_model.media_configs = value

    def save_filter(self, name: str, filters: list[dict]) -> None:
        self.settings_data_model.save_filter(name, filters)

    def delete_filter(self, name: str) -> None:
        self.settings_data_model.delete_filter(name)
