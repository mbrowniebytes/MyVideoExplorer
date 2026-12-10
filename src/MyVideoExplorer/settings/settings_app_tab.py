from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.app_signals_model import SignalFlow, SignalPayload
from MyVideoExplorer.app.app_version import (
    __version__ as app_version,
)
from MyVideoExplorer.app.app_version import (
    format_version_for_display,
)
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.settings.settings_state import (
    SCAN_MEDIA_TIMEOUT_OPTIONS,
    SettingsState,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox


class SettingsAppTab(SettingsBaseTab):
    def __init__(
        self,
        state: SettingsState,
        log_util: LogUtil,
        lang: LangEn,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(log_util, parent)
        self.log_util = log_util
        self.state = state
        self.lang = lang
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 10, 10, 10)
        self._layout.setSpacing(15)

        self._build_ui()
        self._layout.addStretch()

    @property
    def internal_layout(self) -> QVBoxLayout:
        return self._layout

    def _build_ui(self) -> None:
        # App Settings group
        app_group = QGroupBox(self.lang.ui.settings.app.group_title)
        app_layout = QGridLayout()
        app_layout.setSpacing(5)

        row = 0
        # --- Group 1: On App Launch ---
        launch_label = QLabel(self.lang.ui.settings.app.on_app_launch)
        launch_label.setStyleSheet(APP_THEME.label_qss("group_row"))
        app_layout.addWidget(launch_label, row, 0, 1, 1)

        # Separator line between groups
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        separator.setFixedHeight(1)
        separator.setStyleSheet(
            f"background-color: {APP_THEME.border_color}; margin-left: 150px;"
        )
        app_layout.addWidget(separator, row, 0, 1, 2)
        row += 1

        # Auto select folder combo box
        self.app_start_select_prior_combo = SelectComboBox(self)
        self.app_start_select_prior_combo.addItem(
            self.lang.ui.settings.app.first_folder, "auto_select_first_folder"
        )
        self.app_start_select_prior_combo.addItem(
            self.lang.ui.settings.app.prior_folder, "auto_select_prior_folder"
        )

        current_prior_select = getattr(
            self.state, "auto_select_folder", "auto_select_prior_folder"
        )
        index = self.app_start_select_prior_combo.findData(current_prior_select)
        if index >= 0:
            self.app_start_select_prior_combo.setCurrentIndex(index)

        auto_select_label = QLabel(self.lang.ui.settings.app.auto_select_folder)
        auto_select_label.setStyleSheet(APP_THEME.label_qss("nested"))
        auto_select_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(auto_select_label, row, 0)
        app_layout.addWidget(self.app_start_select_prior_combo, row, 1)
        row += 1

        self.app_start_select_prior_combo.setToolTip(
            self.lang.ui.settings.app.auto_select_tooltip
        )

        # App size combo box
        self.launch_app_size_combo = SelectComboBox(self)
        self.launch_app_size_combo.addItem(
            self.lang.ui.settings.app.last_window_size, "app_size_last"
        )
        self.launch_app_size_combo.addItem(
            self.lang.ui.settings.app.maximized, "app_size_maximized"
        )
        self.launch_app_size_combo.addItem("1200x800", "app_size_1200x800")
        self.launch_app_size_combo.addItem("2560x1440", "app_size_2560x1440")
        self.launch_app_size_combo.addItem("1920x1080", "app_size_1920x1080")
        self.launch_app_size_combo.addItem("1600x960", "app_size_1600x960")
        self.launch_app_size_combo.addItem("1400x900", "app_size_1400x900")

        self.launch_app_size_combo.setToolTip(
            self.lang.ui.settings.app.app_size_tooltip
        )

        current_launch_size = getattr(
            self.state, "launch_app_size", "app_size_1200x800"
        )
        if current_launch_size == "app_size_min":
            current_launch_size = "app_size_1200x800"
        index = self.launch_app_size_combo.findData(current_launch_size)
        if index >= 0:
            self.launch_app_size_combo.setCurrentIndex(index)

        self.launch_app_size_combo.currentIndexChanged.connect(
            self._on_launch_app_size_changed
        )
        self.launch_app_size_combo.currentIndexChanged.connect(self._on_setting_changed)

        app_size_label = QLabel(self.lang.ui.settings.app.app_size)
        app_size_label.setStyleSheet(APP_THEME.label_qss("nested"))
        app_size_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(app_size_label, row, 0)
        app_layout.addWidget(self.launch_app_size_combo, row, 1)
        row += 1

        # App position combo box
        self.launch_app_pos_combo = SelectComboBox(self)
        self.launch_app_pos_combo.addItem(
            self.lang.ui.settings.app.last_position, "app_pos_last"
        )
        self.launch_app_pos_combo.addItem(
            self.lang.ui.settings.app.center_center, "app_pos_center_center"
        )
        self.launch_app_pos_combo.addItem(
            self.lang.ui.settings.app.center_bottom, "app_pos_center_bottom"
        )
        self.launch_app_pos_combo.addItem(
            self.lang.ui.settings.app.center_top, "app_pos_center_top"
        )

        self.launch_app_pos_combo.setToolTip(
            self.lang.ui.settings.app.app_position_tooltip
        )

        current_launch_pos = getattr(self.state, "launch_app_pos", "app_pos_last")
        index = self.launch_app_pos_combo.findData(current_launch_pos)
        if index >= 0:
            self.launch_app_pos_combo.setCurrentIndex(index)

        self.launch_app_pos_combo.currentIndexChanged.connect(
            self._on_launch_app_pos_changed
        )
        self.launch_app_pos_combo.currentIndexChanged.connect(self._on_setting_changed)

        app_pos_label = QLabel(self.lang.ui.settings.app.app_position)
        app_pos_label.setStyleSheet(APP_THEME.label_qss("nested"))
        app_pos_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(app_pos_label, row, 0)
        app_layout.addWidget(self.launch_app_pos_combo, row, 1)
        row += 1

        # Loading screen combo box
        self.show_loading_screen_combo = SelectComboBox(self)
        self.show_loading_screen_combo.addItem(self.lang.ui.settings.app.hide, False)
        self.show_loading_screen_combo.addItem(self.lang.ui.settings.app.show, True)

        show_loading = getattr(self.state, "show_loading_screen", True)
        index = self.show_loading_screen_combo.findData(show_loading)
        if index >= 0:
            self.show_loading_screen_combo.setCurrentIndex(index)

        self.show_loading_screen_combo.currentIndexChanged.connect(
            self._on_loading_screen_changed
        )
        self.show_loading_screen_combo.currentIndexChanged.connect(
            self._on_setting_changed
        )
        loading_screen_label = QLabel(self.lang.ui.settings.app.loading_screen)
        loading_screen_label.setStyleSheet(APP_THEME.label_qss("nested"))
        loading_screen_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(loading_screen_label, row, 0)
        app_layout.addWidget(self.show_loading_screen_combo, row, 1)
        row += 1

        # --- Group 2: Media ---
        media_label = QLabel(self.lang.ui.settings.app.media_group)
        media_label.setStyleSheet(APP_THEME.label_qss("group_row"))
        app_layout.addWidget(media_label, row, 0, 1, 1)

        # Separator line between groups
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        separator.setFixedHeight(1)
        separator.setStyleSheet(
            f"background-color: {APP_THEME.border_color}; margin-left: 150px;"
        )
        app_layout.addWidget(separator, row, 0, 1, 2)
        row += 1

        # Scan media timeout combo box
        self.scan_media_timeout_combo = SelectComboBox(self)
        for timeout in SCAN_MEDIA_TIMEOUT_OPTIONS:
            self.scan_media_timeout_combo.addItem(f"{timeout}s", timeout)
        current_timeout = getattr(self.state, "scan_media_timeout_seconds", 120)
        index = self.scan_media_timeout_combo.findData(current_timeout)
        if index < 0:
            index = self.scan_media_timeout_combo.findData(120)
        self.scan_media_timeout_combo.setCurrentIndex(index)
        self.scan_media_timeout_combo.setToolTip(
            self.lang.ui.settings.app.scan_media_timeout_tooltip
        )
        self.scan_media_timeout_combo.currentIndexChanged.connect(
            self._on_scan_media_timeout_changed
        )
        self.scan_media_timeout_combo.currentIndexChanged.connect(
            self._on_setting_changed
        )
        scan_timeout_label = QLabel(self.lang.ui.settings.app.scan_media_timeout)
        scan_timeout_label.setStyleSheet(APP_THEME.label_qss("nested"))
        scan_timeout_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(scan_timeout_label, row, 0)
        app_layout.addWidget(self.scan_media_timeout_combo, row, 1)
        row += 1

        # NFO collapsed by default combo box
        self.nfo_collapsed_default_combo = SelectComboBox(self)
        self.nfo_collapsed_default_combo.addItem(
            self.lang.ui.settings.app.collapsed, True
        )
        self.nfo_collapsed_default_combo.addItem(
            self.lang.ui.settings.app.expanded, False
        )

        nfo_collapsed = getattr(self.state, "nfo_collapsed_by_default", False)
        index = self.nfo_collapsed_default_combo.findData(nfo_collapsed)
        if index >= 0:
            self.nfo_collapsed_default_combo.setCurrentIndex(index)

        self.nfo_collapsed_default_combo.setToolTip(
            self.lang.ui.settings.app.nfo_default_tooltip
        )
        self.nfo_collapsed_default_combo.currentIndexChanged.connect(
            self._on_nfo_collapsed_default_changed
        )
        self.nfo_collapsed_default_combo.currentIndexChanged.connect(
            self._on_setting_changed
        )
        nfo_label = QLabel(self.lang.ui.settings.app.nfo_default_state)
        nfo_label.setStyleSheet(APP_THEME.label_qss("nested"))
        nfo_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(nfo_label, row, 0)
        app_layout.addWidget(self.nfo_collapsed_default_combo, row, 1)
        row += 1

        # Meta collapsed by default combo box
        self.meta_collapsed_default_combo = SelectComboBox(self)
        self.meta_collapsed_default_combo.addItem(
            self.lang.ui.settings.app.collapsed, True
        )
        self.meta_collapsed_default_combo.addItem(
            self.lang.ui.settings.app.expanded, False
        )

        meta_collapsed = getattr(self.state, "meta_collapsed_by_default", False)
        index = self.meta_collapsed_default_combo.findData(meta_collapsed)
        if index >= 0:
            self.meta_collapsed_default_combo.setCurrentIndex(index)

        self.meta_collapsed_default_combo.setToolTip(
            self.lang.ui.settings.app.meta_default_tooltip
        )
        self.meta_collapsed_default_combo.currentIndexChanged.connect(
            self._on_meta_collapsed_default_changed
        )
        self.meta_collapsed_default_combo.currentIndexChanged.connect(
            self._on_setting_changed
        )
        meta_label = QLabel(self.lang.ui.settings.app.meta_default_state)
        meta_label.setStyleSheet(APP_THEME.label_qss("nested"))
        meta_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(meta_label, row, 0)
        app_layout.addWidget(self.meta_collapsed_default_combo, row, 1)
        row += 1

        # --- Group 3: App ---
        app_label = QLabel(self.lang.ui.settings.app.app_group)
        app_label.setStyleSheet(APP_THEME.label_qss("group_row"))
        app_layout.addWidget(app_label, row, 0, 1, 1)

        # Separator line between groups
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        separator.setFixedHeight(1)
        separator.setStyleSheet(
            f"background-color: {APP_THEME.border_color}; margin-left: 150px;"
        )
        app_layout.addWidget(separator, row, 0, 1, 2)
        row += 1

        # Logging level combo box - populated from LogUtil.LEVEL_MAP
        self.logging_level_combo = SelectComboBox(self)
        for label in LogUtil.LEVEL_MAP:
            # Use capitalized display label matching the original format
            display_label = label.capitalize()
            self.logging_level_combo.addItem(display_label, label)

        # Set current value from state if available, default to info
        current_level = getattr(self.state, "log_level", "info")
        index = self.logging_level_combo.findData(current_level)
        if index >= 0:
            self.logging_level_combo.setCurrentIndex(index)

        self.logging_level_combo.setToolTip(
            self.lang.ui.settings.app.logging_level_tooltip
        )
        logging_label = QLabel(self.lang.ui.settings.app.logging_level)
        logging_label.setStyleSheet(APP_THEME.label_qss("nested"))
        logging_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        app_layout.addWidget(logging_label, row, 0)
        app_layout.addWidget(self.logging_level_combo, row, 1)

        app_group.setLayout(app_layout)
        self.internal_layout.addWidget(app_group)

        # Version label (subtle, below settings)
        version_label = QLabel(
            f"MyVideoExplorer v{format_version_for_display(app_version)}"
        )
        version_label.setStyleSheet(APP_THEME.label_qss("meta"))
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.internal_layout.addWidget(version_label)

        # Add stretch to push save button to bottom
        self.internal_layout.addStretch(2)

        # Save App Settings button - bottom right, centered
        save_btn_container = QWidget(self)
        save_btn_layout = QHBoxLayout(save_btn_container)
        save_btn_layout.setContentsMargins(20, 15, 20, 15)

        self.save_btn = QPushButton(self.lang.ui.settings.app.save_btn, parent=self)
        self.save_btn.setFixedWidth(200)
        self.save_btn.clicked.connect(self._save_app_settings)

        self.reset_btn = self._build_reset_button(
            self.lang.ui.settings.app.reset_btn, self.reset_settings
        )

        spacer = QWidget(self)
        spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        save_btn_layout.addWidget(self.reset_btn)
        save_btn_layout.addWidget(spacer)
        save_btn_layout.addWidget(self.save_btn)
        self.internal_layout.addWidget(
            save_btn_container,
            alignment=Qt.AlignmentFlag.AlignBottom,
        )

        self.logging_level_combo.currentIndexChanged.connect(self._on_setting_changed)
        self.app_start_select_prior_combo.currentIndexChanged.connect(
            self._on_setting_changed
        )
        self.launch_app_pos_combo.currentIndexChanged.connect(self._on_setting_changed)

    def apply_theme(self) -> None:
        super().apply_theme()
        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self.setFont(font)

    def _on_launch_app_size_changed(self, index: int) -> None:

        value = self.launch_app_size_combo.itemData(
            index, role=Qt.ItemDataRole.UserRole
        )
        if not value:
            return

        if self.log_util is not None:
            self.log_util.debug(
                f"_on_launch_app_size_changed: index:{index} value:{value}"
            )
        self.state.launch_app_size = value

        self.state.window_size_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Launch app size was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def _on_launch_app_pos_changed(self, index: int) -> None:

        value = self.launch_app_pos_combo.itemData(index, role=Qt.ItemDataRole.UserRole)
        if not value:
            return

        if self.log_util is not None:
            self.log_util.debug(
                f"_on_launch_app_pos_changed: index:{index} value:{value}"
            )

        self.state.window_pos_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Launch app position was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def _on_loading_screen_changed(self, index: int) -> None:
        value = self.show_loading_screen_combo.itemData(
            index, role=Qt.ItemDataRole.UserRole
        )
        self.state.show_loading_screen = value

        self.state.settings_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Show loading screen setting was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def _on_scan_media_timeout_changed(self, index: int) -> None:
        value = self.scan_media_timeout_combo.itemData(
            index, role=Qt.ItemDataRole.UserRole
        )
        if value not in SCAN_MEDIA_TIMEOUT_OPTIONS:
            return
        self.state.scan_media_timeout_seconds = value
        self.state.settings_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Scan media timeout setting was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def _on_nfo_collapsed_default_changed(self, index: int) -> None:
        value = self.nfo_collapsed_default_combo.itemData(
            index, role=Qt.ItemDataRole.UserRole
        )
        self.state.nfo_collapsed_by_default = value
        self.state.settings_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="NFO default collapse setting was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def _on_meta_collapsed_default_changed(self, index: int) -> None:
        value = self.meta_collapsed_default_combo.itemData(
            index, role=Qt.ItemDataRole.UserRole
        )
        self.state.meta_collapsed_by_default = value
        self.state.settings_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Meta default collapse setting was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def reset_settings(self) -> None:
        """Reset settings for this tab."""
        self.state.load_app()
        launch_size = getattr(self.state, "launch_app_size", "app_size_1200x800")
        if launch_size == "app_size_min":
            launch_size = "app_size_1200x800"
        self._set_combo_data(self.logging_level_combo, self.state.log_level)
        self._set_combo_data(
            self.app_start_select_prior_combo,
            getattr(self.state, "auto_select_folder", "auto_select_prior_folder"),
        )
        self._set_combo_data(self.launch_app_size_combo, launch_size)
        self._set_combo_data(
            self.launch_app_pos_combo,
            getattr(self.state, "launch_app_pos", "app_pos_last"),
        )
        self._set_combo_data(
            self.show_loading_screen_combo,
            getattr(self.state, "show_loading_screen", True),
        )
        self._set_combo_data(
            self.scan_media_timeout_combo, self.state.scan_media_timeout_seconds
        )
        self._set_combo_data(
            self.nfo_collapsed_default_combo,
            getattr(self.state, "nfo_collapsed_by_default", False),
        )
        self._set_combo_data(
            self.meta_collapsed_default_combo,
            getattr(self.state, "meta_collapsed_by_default", False),
        )

        self.reset_save_button()
        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="App Settings Reset",
                description="App settings were reset to defaults.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        if self.log_util is not None:
            self.log_util.info("App Settings reset")

    @staticmethod
    def _set_combo_data(combo: SelectComboBox, value: Any) -> None:
        index = combo.findData(value)
        if index < 0:
            return
        was_blocked = combo.blockSignals(True)
        try:
            combo.setCurrentIndex(index)
        finally:
            combo.blockSignals(was_blocked)

    def _save_app_settings(self) -> bool:
        """Save only App tab settings."""
        # Save Show Loading Screen setting
        current_index = self.show_loading_screen_combo.currentIndex()
        if current_index >= 0:
            self.state.show_loading_screen = self.show_loading_screen_combo.itemData(
                current_index
            )

        current_index = self.scan_media_timeout_combo.currentIndex()
        if current_index >= 0:
            self.state.scan_media_timeout_seconds = (
                self.scan_media_timeout_combo.itemData(current_index)
            )

        # Get current logging level
        current_index = self.logging_level_combo.currentIndex()
        if current_index >= 0:
            log_level = self.logging_level_combo.itemData(current_index)
            self.state.log_level = log_level

        # Save prior folder selection setting
        current_index = self.app_start_select_prior_combo.currentIndex()
        if current_index >= 0:
            self.state.auto_select_folder = self.app_start_select_prior_combo.itemData(
                current_index
            )

        current_index = self.launch_app_size_combo.currentIndex()
        if current_index >= 0:
            self.state.launch_app_size = self.launch_app_size_combo.itemData(
                current_index
            )

        current_index = self.launch_app_pos_combo.currentIndex()
        if current_index >= 0:
            self.state.launch_app_pos = self.launch_app_pos_combo.itemData(
                current_index
            )

        # Save NFO collapsed default setting
        current_index = self.nfo_collapsed_default_combo.currentIndex()
        if current_index >= 0:
            self.state.nfo_collapsed_by_default = (
                self.nfo_collapsed_default_combo.itemData(current_index)
            )

        # Save Meta collapsed default setting
        current_index = self.meta_collapsed_default_combo.currentIndex()
        if current_index >= 0:
            self.state.meta_collapsed_by_default = (
                self.meta_collapsed_default_combo.itemData(current_index)
            )

        if not self._save_with_feedback(self.state.save_app):
            return False
        self.reset_save_button()
        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="App Settings Saved",
                description="App settings were saved.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        # print("App Settings saved")
        return True
