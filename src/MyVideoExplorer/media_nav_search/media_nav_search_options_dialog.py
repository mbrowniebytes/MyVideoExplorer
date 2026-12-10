from __future__ import annotations

from collections.abc import Callable
from math import sqrt
from typing import Any

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_nav_search.media_nav_search_chip_container import (
    MediaNavSearchChipContainer,
)
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    DATE_OPERATORS,
    QTY_OPERATORS,
    MediaNavSearchCriteria,
    media_nav_search_criteria_as_filters,
)
from MyVideoExplorer.tag_cloud.tag_util import get_contrast_text_color
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox

_PERSON_LABELS = {"actor": "Actor", "director": "Director"}
_YEAR_OPERATORS = {"=": "=", "!=": "!=", ">": ">", ">=": ">=", "<": "<", "<=": "<="}
_UNSET_DATE = QDate(1900, 1, 1)


class MediaNavSearchOptionsDialog(QDialog):
    criteria_changed = Signal()
    tag_remove_requested = Signal(str)
    create_filter_requested = Signal()

    def __init__(
        self, parent: QWidget | None = None, lang: LangEn | None = None
    ) -> None:
        super().__init__(parent)
        self.lang = lang or LangEn()
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle(self.lang.ui.media_nav_search.options_title)
        self.setStyleSheet(APP_THEME.container_qss())
        self._selected_tags: list[str] = []
        self._tag_colors: dict[str, str] = {}

        layout = QVBoxLayout(self)
        layout.setSpacing(5)
        self.setStyleSheet(
            APP_THEME.container_qss()
            + f"""
            QRadioButton {{
                color: {APP_THEME.text_color};
                spacing: 8px;
            }}
            QRadioButton::indicator {{
                width: 16px;
                height: 16px;
                border: 2px solid {APP_THEME.border_color};
                border-radius: 9px;
                background-color: {APP_THEME.background_color};
            }}
            QRadioButton::indicator:checked {{
                border: 2px solid {APP_THEME.config.color_interaction_selected};
                background-color: {APP_THEME.config.color_interaction_selected};
            }}
            QRadioButton:checked {{
                color: {APP_THEME.config.color_interaction_selected_text};
                font-weight: bold;
            }}
            """
        )

        self.name_radios: dict[str, QRadioButton] = {}
        self.name_group = QButtonGroup(self)
        self.name_group.setExclusive(True)
        name_row = QHBoxLayout()
        for field in ("movie_name", "folder_name", "file_name"):
            label = (
                self.lang.ui.media_nav_search.movie_name
                if field == "movie_name"
                else (
                    self.lang.ui.media_nav_search.folder_name
                    if field == "folder_name"
                    else self.lang.ui.media_nav_search.file_name
                )
            )
            radio = QRadioButton(label, self)
            radio.setObjectName(f"search_name_{field}")
            self.name_radios[field] = radio
            self.name_group.addButton(radio)
            name_row.addWidget(radio)
            radio.toggled.connect(self.criteria_changed)
        layout.addLayout(name_row)
        self.name_radios["movie_name"].setChecked(True)
        self._add_separator(layout)

        self.person_radios: dict[str, QRadioButton] = {}
        self.person_inputs: dict[str, QLineEdit] = {}
        self.person_group = QButtonGroup(self)
        self.person_group.setExclusive(True)
        person_row = QHBoxLayout()
        for field, label in _PERSON_LABELS.items():
            radio = QRadioButton(label, self)
            radio.setObjectName(f"search_person_{field}")
            query = QLineEdit(self)
            query.setObjectName(f"search_{field}_query")
            query.setPlaceholderText(
                self.lang.ui.media_nav_search.search_person_placeholder.format(
                    label=label.lower()
                )
            )
            self.person_radios[field] = radio
            self.person_inputs[field] = query
            self.person_group.addButton(radio)
            person_row.addWidget(radio)
            person_row.addWidget(query, 1)
            radio.toggled.connect(self.criteria_changed)
            query.textChanged.connect(self.criteria_changed)
        layout.addLayout(person_row)
        self.person_radios["director"].setChecked(True)
        self._add_separator(layout)

        self.year_checkbox = QCheckBox(self.lang.ui.media_nav_search.year, self)
        self.year_operator = self._make_operator_combo(_YEAR_OPERATORS)
        self.year_combo = SelectComboBox(self)
        self.year_combo.setObjectName("search_year_combo")
        self.year_combo.addItem(self.lang.ui.media_nav_search.any_year, userData=None)
        year_values = list(range(QDate.currentDate().year(), 1949, -1)) + list(
            range(1940, 1899, -10)
        )
        for year in year_values:
            self.year_combo.addItem(str(year), userData=year)
        for index in range(self.year_combo.count()):
            self.year_combo.setItemData(
                index,
                Qt.AlignmentFlag.AlignLeft,
                Qt.ItemDataRole.TextAlignmentRole,
            )
        self.year_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        year_label_width = max(
            self.year_combo.fontMetrics().horizontalAdvance(str(year))
            for year in year_values
        )
        any_label_width = self.year_combo.fontMetrics().horizontalAdvance("- Any -")
        self.year_combo.setFixedWidth(max(year_label_width, any_label_width) + 56)
        self.year_checkbox.toggled.connect(self.year_combo.setEnabled)
        self.year_checkbox.toggled.connect(self.year_operator.setEnabled)
        self.year_checkbox.toggled.connect(self.criteria_changed)
        self.year_operator.currentIndexChanged.connect(self.criteria_changed)
        self.year_combo.currentIndexChanged.connect(self.criteria_changed)
        self.year_combo.setEnabled(False)
        self.year_operator.setEnabled(False)
        year_row = QHBoxLayout()
        year_row.addWidget(self.year_checkbox)
        year_row.addWidget(self.year_operator)
        year_row.addWidget(self.year_combo)
        year_row.addStretch(1)
        layout.addLayout(year_row)

        self.qty_checkbox = QCheckBox(self.lang.ui.media_nav_search.qty_played, self)
        self.qty_operator = self._make_operator_combo(QTY_OPERATORS)
        self.qty_value = QSpinBox(self)
        self.qty_value.setObjectName("search_qty_value")
        self.qty_value.setRange(-1, 2_147_483_647)
        self.qty_value.setSpecialValueText("")
        self.qty_value.setFixedWidth(
            self.qty_value.fontMetrics().horizontalAdvance("00000") + 72
        )
        self.qty_value.lineEdit().setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.qty_checkbox.toggled.connect(self.qty_operator.setEnabled)
        self.qty_checkbox.toggled.connect(self.qty_value.setEnabled)
        self.qty_operator.setEnabled(False)
        self.qty_value.setEnabled(False)
        qty_row = QHBoxLayout()
        qty_row.addWidget(self.qty_checkbox)
        qty_row.addWidget(self.qty_operator)
        qty_row.addWidget(self.qty_value)
        qty_row.addStretch(1)
        layout.addLayout(qty_row)

        self.date_checkbox = QCheckBox(
            self.lang.ui.media_nav_search.date_last_played, self
        )
        self.date_operator = self._make_operator_combo(DATE_OPERATORS)
        self.date_start = self._make_date_edit()
        self.date_checkbox.toggled.connect(self.date_operator.setEnabled)
        self.date_checkbox.toggled.connect(self.date_start.setEnabled)
        self.date_operator.setEnabled(False)
        self.date_start.setEnabled(False)
        date_row = QHBoxLayout()
        date_row.addWidget(self.date_checkbox)
        date_row.addWidget(self.date_operator)
        date_row.addWidget(self.date_start)
        date_row.addStretch(1)
        layout.addLayout(date_row)
        self._add_separator(layout)

        tag_row = QHBoxLayout()
        self.tags_checkbox = QCheckBox(
            self.lang.ui.media_nav_search.tags_checkbox, self
        )
        self.select_tags_button = self._make_button(
            self.lang.ui.media_nav_search.select_tags, "fa6s.tag"
        )
        self.select_tags_button.setEnabled(False)
        self.tags_checkbox.toggled.connect(self.select_tags_button.setEnabled)
        self.tags_checkbox.toggled.connect(self.criteria_changed)
        self.select_tags_button.clicked.connect(self.criteria_changed)
        tag_row.addWidget(self.tags_checkbox)
        tag_row.addStretch(1)
        tag_row.addWidget(self.select_tags_button)
        layout.addLayout(tag_row)
        self.selected_tags_container = MediaNavSearchChipContainer(self)
        layout.addWidget(self.selected_tags_container)

        # Create Filter button at bottom-right
        bottom_row = QHBoxLayout()
        bottom_row.addStretch(1)
        self.create_filter_button = self._make_button(
            self.lang.ui.media_nav_search.create_filter, "fa6s.circle-plus"
        )
        self.create_filter_button.clicked.connect(self._on_create_filter)
        bottom_row.addWidget(self.create_filter_button)
        layout.addLayout(bottom_row)

        for checkbox in (self.qty_checkbox, self.date_checkbox):
            checkbox.toggled.connect(self.criteria_changed)
        for control in (
            self.qty_operator,
            self.date_operator,
        ):
            control.currentIndexChanged.connect(self.criteria_changed)
        self.qty_value.valueChanged.connect(self.criteria_changed)
        self.date_start.dateChanged.connect(self.criteria_changed)

    @staticmethod
    def _add_separator(layout: QVBoxLayout) -> None:
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(separator)

    def _add_filter_row(
        self,
        layout: QVBoxLayout,
        checkbox: QCheckBox,
        controls: list[QWidget],
    ) -> None:
        row = QHBoxLayout()
        row.addWidget(checkbox)
        row.addStretch(1)
        for control in controls:
            row.addWidget(control)
        layout.addLayout(row)
        for control in controls:
            checkbox.toggled.connect(control.setEnabled)
            control.setEnabled(checkbox.isChecked())

    def _make_operator_combo(self, operators: dict[str, str]) -> QComboBox:
        combo = SelectComboBox(self)
        combo.addItems(list(operators))
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setFixedWidth(max(combo.sizeHint().width(), 42))
        return combo

    @staticmethod
    def _make_button(label: str, icon_name: str) -> ActionButton:
        button = ActionButton(icon_name=icon_name, tooltip=label)
        button.setFixedSize(36, 32)
        return button

    def _make_date_edit(self) -> QDateEdit:
        edit = QDateEdit(self)
        edit.setCalendarPopup(True)
        edit.setMinimumDate(_UNSET_DATE)
        edit.setMaximumDate(QDate.currentDate())
        edit.setDate(QDate.currentDate())
        edit.setDisplayFormat("yyyy-MM-dd")
        edit.setMinimumWidth(edit.fontMetrics().horizontalAdvance("YYYY-MM-DD") + 48)
        edit.lineEdit().setAlignment(Qt.AlignmentFlag.AlignLeft)
        return edit

    def selected_name_field(self) -> str:
        return next(
            field for field, radio in self.name_radios.items() if radio.isChecked()
        )

    def selected_person_field(self) -> str | None:
        return next(
            (field for field, radio in self.person_radios.items() if radio.isChecked()),
            None,
        )

    def selected_fields(self) -> frozenset[str]:
        fields: set[str] = set()
        if self.year_checkbox.isChecked() and self.year_combo.currentData() is not None:
            fields.add("year")
        if self.tags_checkbox.isChecked() and self._selected_tags:
            fields.add("tags")
        if self.qty_checkbox.isChecked() and self.qty_value.value() >= 0:
            fields.add("qty_played")
        if self.date_checkbox.isChecked() and self.date_start.date() != _UNSET_DATE:
            fields.add("last_played")
        return frozenset(fields)

    @property
    def selected_tags(self) -> list[str]:
        return list(getattr(self, "_selected_tags", []))

    def set_selected_tags(self, tags: list[str]) -> None:
        self._selected_tags = list(tags)
        self.selected_tags_container.clear()
        self.selected_tags_container.setVisible(bool(tags))
        colors = getattr(self, "_tag_colors", {})
        counts = getattr(self, "_tag_counts", {})
        maximum_qty = max(counts.values()) if counts else 0
        for tag in tags:
            color = colors.get(tag.casefold(), "#808080")
            qty = counts.get(tag.casefold(), 0)
            font_size = self._compute_tag_font_size(qty, maximum_qty)
            chip = self._make_tag_chip(
                tag,
                self.lang.ui.media_nav_search.remove_tag.format(tag=tag),
                lambda current=tag: self.tag_remove_requested.emit(current),
                color=color,
                font_size=font_size,
            )
            self.selected_tags_container.flow_layout.addWidget(chip)
        self.selected_tags_container.refresh_height()
        self.criteria_changed.emit()

    def set_tag_colors(self, colors: dict[str, str]) -> None:
        self._tag_colors = dict(colors)
        self.set_selected_tags(self.selected_tags)

    def set_tag_counts(self, counts: dict[str, int]) -> None:
        self._tag_counts = dict(counts)
        self.set_selected_tags(self.selected_tags)

    def qty_criteria(self) -> tuple[str, int | None]:
        return (
            self.qty_operator.currentText(),
            self.qty_value.value() if self.qty_value.value() >= 0 else None,
        )

    def date_criteria(self) -> tuple[str, str | None]:
        operator = self.date_operator.currentText()
        start = (
            None
            if self.date_start.date() == _UNSET_DATE
            else self.date_start.date().toString("yyyy-MM-dd")
        )
        return operator, start

    def clear_values(self) -> None:
        for query in self.person_inputs.values():
            query.clear()
        self.year_combo.setCurrentIndex(0)
        self.set_selected_tags([])
        self.qty_value.setValue(-1)
        self.date_start.setDate(QDate.currentDate())
        self.date_checkbox.setChecked(False)
        self.criteria_changed.emit()

    @staticmethod
    def collect_criteria_as_filters(
        criteria: MediaNavSearchCriteria,
    ) -> list[dict[str, Any]]:
        """Convert the caller's explicit search snapshot to saved-filter criteria."""
        return media_nav_search_criteria_as_filters(criteria)

    def _on_create_filter(self) -> None:
        """Ask the owning search widget to create filters from its criteria."""
        self.create_filter_requested.emit()

    QUICK_SEARCH_MIN_FONT_SIZE = 7
    QUICK_SEARCH_MAX_FONT_SIZE = 12

    @staticmethod
    def _make_chip(
        label: str,
        tooltip: str,
        on_click: Callable[[], None],
        *,
        color: str | None = None,
        font_size: int | None = None,
    ) -> QToolButton:
        chip = DelayedDeleteButton()
        chip.setText(label)
        chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        chip.setToolTip(tooltip)
        if font_size is not None:
            font = chip.font()
            font.setPointSize(font_size)
            chip.setFont(font)
            # Scale the chip's minimum height to match the font size
            min_h = font_size + 10
            chip.setMinimumHeight(min_h)
        if color:
            chip.setStyleSheet(
                f"QToolButton {{ color: {get_contrast_text_color(color)}; "
                f"background-color: {color}; border-radius: 4px; padding: 2px 6px; }}"
            )
        else:
            chip.setStyleSheet(
                "QToolButton { border: 1px solid palette(mid); "
                "border-radius: 4px; padding: 2px 6px; }"
            )
        chip.clicked.connect(lambda _checked=False: on_click())
        return chip

    @staticmethod
    def _make_tag_chip(
        label: str,
        tooltip: str,
        on_click: Callable[[], None],
        *,
        color: str | None = None,
        font_size: int | None = None,
    ) -> QWidget:
        """Create a tag chip with the tag name and an X remove button on the right."""
        chip = QWidget()
        layout = QHBoxLayout(chip)
        layout.setContentsMargins(6, 2, 2, 2)
        layout.setSpacing(2)

        tag_label = QLabel(label, chip)
        tag_label.setCursor(Qt.CursorShape.PointingHandCursor)
        tag_label.setToolTip(tooltip)
        if font_size is not None:
            font = tag_label.font()
            font.setPointSize(font_size)
            tag_label.setFont(font)
            min_h = font_size + 10
            chip.setMinimumHeight(min_h)
        if color:
            tag_label.setStyleSheet(
                f"QLabel {{ color: {get_contrast_text_color(color)}; }}"
            )

        x_button = QToolButton(chip)
        x_button.setIcon(APP_THEME.icon("fa6s.xmark"))
        x_button.setCursor(Qt.CursorShape.PointingHandCursor)
        x_button.setAutoRaise(True)
        x_button.setToolTip(tooltip)
        x_button.clicked.connect(lambda _checked=False: on_click())
        if color:
            x_button.setStyleSheet(
                APP_THEME.colored_close_icon_button_qss(get_contrast_text_color(color))
            )

        layout.addWidget(tag_label)
        layout.addWidget(x_button)

        if color:
            chip.setStyleSheet(
                f"QWidget {{ background-color: {color}; border-radius: 4px; }}"
            )
        else:
            chip.setStyleSheet(
                "QWidget { border: 1px solid palette(mid); border-radius: 4px; }"
            )
        return chip

    @staticmethod
    def _compute_tag_font_size(
        qty: int, maximum_qty: int, min_size: int = 7, max_size: int = 12
    ) -> int:
        """Compute a scaled font size for a tag chip based on its quantity."""
        if qty == 0:
            return max(min_size - 2, 5)
        if maximum_qty == 0:
            return min_size
        size = round(min_size + (max_size - min_size) * sqrt(qty / maximum_qty))
        return max(size, min_size)
