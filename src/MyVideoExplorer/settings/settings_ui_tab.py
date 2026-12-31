from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QStandardItemModel
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.settings.settings_state import FONT_SIZE_OPTIONS, SettingsState
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.combo_boxes.combo_box_delegate import (
    GroupedComboBoxDelegate,
)
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox


class SettingsUITab(SettingsBaseTab):
    def __init__(
        self,
        state: SettingsState,
        log_util: LogUtil,
        file_util: FileUtil,
        lang: LangEn,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(log_util, parent)
        self.file_util = file_util
        self.state = state
        self.lang = lang

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        self.main_widget = QWidget(self)
        self.content_layout = QVBoxLayout(self.main_widget)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(15)

        self._build_ui()
        self.content_layout.addStretch()

        scroll.setWidget(self.main_widget)
        self._layout.addWidget(scroll)

    def _build_ui(self) -> None:
        display_group = QGroupBox(self.lang.ui.settings.settings_ui.group_title)
        display_layout = QFormLayout(display_group)

        # Font size
        self.font_size_combo = SelectComboBox(self)
        current_index = 0
        for index, font_size in enumerate(FONT_SIZE_OPTIONS):
            if font_size == APP_THEME.font_size:
                current_index = index
            self.font_size_combo.addItem(str(font_size), font_size)
        self.font_size_combo.setCurrentIndex(current_index)

        self.font_size_combo.currentIndexChanged.connect(self._on_font_size_changed)
        self.font_size_combo.currentIndexChanged.connect(self._on_setting_changed)

        display_layout.addRow(
            self.lang.ui.settings.settings_ui.font_size, self.font_size_combo
        )

        # App Font
        self.font_family_combo = SelectComboBox(self)

        path_to_fonts = self.file_util.get_resource_path("asset/fonts")
        fonts_dir = Path(path_to_fonts)

        ttf_fonts = list(fonts_dir.glob("*.ttf"))

        current_font = APP_THEME.font_family
        main_current_family = current_font.split(",")[0].strip()

        current_index = -1
        for font_file in ttf_fonts:
            font_id = QFontDatabase.addApplicationFont(str(font_file))
            if font_id == -1:
                continue
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                family = families[0]
                self.font_family_combo.addItem(family, font_file.name)

                # Style each item with its own font for preview
                index = self.font_family_combo.count() - 1
                item_font = QFont(family, 12)
                self.font_family_combo.setItemData(
                    index, item_font, Qt.ItemDataRole.FontRole
                )

                if family == main_current_family:
                    current_index = self.font_family_combo.count() - 1

        if current_index != -1:
            self.font_family_combo.setCurrentIndex(current_index)

        self.font_family_combo.currentIndexChanged.connect(self._on_font_family_changed)
        # self.font_family_combo.currentIndexChanged.connect(self._on_setting_changed)

        display_layout.addRow(
            self.lang.ui.settings.settings_ui.app_font, self.font_family_combo
        )

        # Indentation Indicator
        self.indent_indicator_combo = SelectComboBox(self)
        indent_groups = [
            (
                self.lang.ui.settings.settings_ui.indent_dots,
                [
                    ("•", self.lang.ui.settings.settings_ui.indent_bullet),
                    ("・", self.lang.ui.settings.settings_ui.indent_middle_dot),
                    (".", self.lang.ui.settings.settings_ui.indent_period),
                    ("▪", self.lang.ui.settings.settings_ui.indent_small_square),
                ],
            ),
            (
                self.lang.ui.settings.settings_ui.indent_lines,
                [
                    ("-", self.lang.ui.settings.settings_ui.indent_hyphen),
                    (" ", self.lang.ui.settings.settings_ui.indent_space),
                    ("─", self.lang.ui.settings.settings_ui.indent_line_sep),
                    ("├", self.lang.ui.settings.settings_ui.indent_tree_branch),
                    ("_", self.lang.ui.settings.settings_ui.indent_underscore),
                    ("│", self.lang.ui.settings.settings_ui.indent_vertical_bar),
                ],
            ),
            (
                self.lang.ui.settings.settings_ui.indent_arrows,
                [
                    ("→", self.lang.ui.settings.settings_ui.indent_arrow),
                    ("◂", self.lang.ui.settings.settings_ui.indent_left_triangle),
                    ("▸", self.lang.ui.settings.settings_ui.indent_right_triangle),
                    (
                        "▹",
                        self.lang.ui.settings.settings_ui.indent_right_triangle_small,
                    ),
                ],
            ),
        ]
        indent_group_headers = [group[0] for group in indent_groups]
        current_index = 0
        index = 0
        for group_name, options in indent_groups:
            # Add group header as a disabled item
            self.indent_indicator_combo.addItem(group_name)
            header_index = self.indent_indicator_combo.count() - 1
            model = self.indent_indicator_combo.model()
            if model is not None and isinstance(model, QStandardItemModel):
                item = model.item(header_index)
                if item is not None:
                    item.setEnabled(False)
            index += 1
            for value, label in options:
                if value == APP_THEME.indent_indicator:
                    current_index = index
                self.indent_indicator_combo.addItem("    " + label, value)
                index += 1
        self.indent_indicator_combo.setCurrentIndex(current_index)
        # Apply grouped delegate for extra height on group headers
        self.indent_indicator_combo.setItemDelegate(
            GroupedComboBoxDelegate(indent_group_headers, self.indent_indicator_combo)
        )

        self.indent_indicator_combo.currentIndexChanged.connect(
            self._on_indent_indicator_changed
        )
        self.indent_indicator_combo.currentIndexChanged.connect(
            self._on_setting_changed
        )

        display_layout.addRow(
            self.lang.ui.settings.settings_ui.folder_indentation,
            self.indent_indicator_combo,
        )

        self.content_layout.addWidget(display_group)

        # Add stretch to push save button to bottom even when content is short
        self.content_layout.addStretch(2)

        # Move Save UI Settings button to bottom-right, centered
        save_btn_container = QWidget(self)
        save_btn_layout = QHBoxLayout(save_btn_container)
        save_btn_layout.setContentsMargins(20, 15, 20, 15)

        self.save_btn = QPushButton(
            self.lang.ui.settings.settings_ui.save_btn, parent=self
        )
        self.save_btn.clicked.connect(self._save_ui_settings)

        self.reset_btn = self._build_reset_button(
            self.lang.ui.settings.settings_ui.reset_btn, self.reset_settings
        )

        spacer = QWidget(self)
        spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        save_btn_layout.addWidget(self.reset_btn)
        save_btn_layout.addWidget(spacer)
        save_btn_layout.addWidget(self.save_btn)
        self.content_layout.addWidget(
            save_btn_container,
            # alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
            alignment=Qt.AlignmentFlag.AlignBottom,
        )

    def reset_settings(self) -> None:
        """Reset settings for this tab."""
        previous_indicator = APP_THEME.indent_indicator
        self.state.load_ui()
        combos = (
            self.font_size_combo,
            self.font_family_combo,
            self.indent_indicator_combo,
        )
        previous_blocked = [combo.blockSignals(True) for combo in combos]
        try:
            for i in range(self.font_size_combo.count()):
                if self.font_size_combo.itemData(i) == APP_THEME.font_size:
                    self.font_size_combo.setCurrentIndex(i)
                    break

            main_current_family = APP_THEME.font_family.split(",")[0].strip()
            for i in range(self.font_family_combo.count()):
                if self.font_family_combo.itemText(i) == main_current_family:
                    self.font_family_combo.setCurrentIndex(i)
                    break

            for i in range(self.indent_indicator_combo.count()):
                if (
                    self.indent_indicator_combo.itemData(i)
                    == APP_THEME.indent_indicator
                ):
                    self.indent_indicator_combo.setCurrentIndex(i)
                    break
        finally:
            for combo, was_blocked in zip(combos, previous_blocked):
                combo.blockSignals(was_blocked)

        APP_THEME.refresh_theme()
        if previous_indicator != APP_THEME.indent_indicator:
            self.state.settings_changed.emit(
                SignalPayload(
                    data=APP_THEME.indent_indicator,
                    sender=self.__class__.__name__,
                    name="Settings Changed",
                    description="Indentation indicator was reset.",
                    flow=SignalFlow.USER_INPUT,
                )
            )
        self.reset_save_button()
        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="UI Settings Reset",
                description="UI settings were reset to defaults.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        if self.log_util is not None:
            self.log_util.info("UI Settings reset")

    def _on_font_size_changed(self, index: int) -> None:
        value = self.font_size_combo.itemData(index, role=Qt.ItemDataRole.UserRole)
        if not value:
            return
        if value == APP_THEME.font_size:
            return
        if value < 15 or value > 25:
            return

        if self.log_util is not None:
            self.log_util.debug(f"_on_font_size_changed: index:{index} value:{value}")
        APP_THEME.font_size = value
        # Block signals on spinbox before refresh_theme to prevent re-triggering during apply_theme
        self.font_size_combo.blockSignals(True)
        try:
            APP_THEME.refresh_theme()
        finally:
            self.font_size_combo.blockSignals(False)

        self.state.settings_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Font size was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        self._on_setting_changed()

    def _on_font_family_changed(self, index: int) -> None:
        family = self.font_family_combo.itemText(index)
        if not family:
            return
        if family == APP_THEME.font_family:
            return

        # print(f"_on_font_family_changed: index:{index} family:{family}")
        APP_THEME.font_family = family
        # Block signals on combo before refresh_theme to prevent re-triggering during apply_theme
        self.font_family_combo.blockSignals(True)
        try:
            APP_THEME.refresh_theme()
        finally:
            self.font_family_combo.blockSignals(False)

        # self.state.settings_changed.emit(
        #     SignalPayload(
        #         data=family,
        #         sender=self.__class__.__name__,
        #         name="Settings Changed",
        #         description="Font family was changed.",
        #         flow=SignalFlow.USER_INPUT,
        #     )
        # )
        self._on_setting_changed()

    def _on_indent_indicator_changed(self, index: int) -> None:
        value = self.indent_indicator_combo.itemData(
            index, role=Qt.ItemDataRole.UserRole
        )
        if value is None:
            return
        if value == APP_THEME.indent_indicator:
            return

        APP_THEME.indent_indicator = value
        self.state.settings_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Indentation indicator was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        self._on_setting_changed()

    def _save_ui_settings(self) -> bool:
        """Save only UI tab settings."""
        if not self._save_with_feedback(self.state.save_ui):
            return False
        self.reset_save_button()
        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="UI Settings Saved",
                description="UI settings were saved.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        if self.log_util is not None:
            self.log_util.info("UI Settings saved")
        return True

    def apply_theme(self) -> None:
        super().apply_theme()
        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self.setFont(font)

        self.main_widget.setFont(font)
