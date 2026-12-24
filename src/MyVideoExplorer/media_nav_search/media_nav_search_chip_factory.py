from __future__ import annotations

from collections.abc import Callable
from math import sqrt

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from MyVideoExplorer.tag_cloud.tag_util import get_contrast_text_color
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton


class MediaNavSearchChipFactory:
    @staticmethod
    def make_chip(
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
            chip.setMinimumHeight(font_size + 10)
        if color:
            chip.setStyleSheet(APP_THEME.colored_button_qss(color))
        else:
            chip.setStyleSheet(APP_THEME.neutral_chip_button_qss())
        chip.clicked.connect(lambda _checked=False: on_click())
        return chip

    @staticmethod
    def make_tag_chip(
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
            chip.setMinimumHeight(font_size + 10)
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
                APP_THEME.colored_close_icon_button_qss(
                    get_contrast_text_color(color)
                )
            )

        layout.addWidget(tag_label)
        layout.addWidget(x_button)

        if color:
            chip.setStyleSheet(APP_THEME.colored_chip_qss(color))
        else:
            chip.setStyleSheet(APP_THEME.neutral_chip_qss())
        return chip

    @staticmethod
    def compute_tag_font_size(
        qty: int, maximum_qty: int, min_size: int = 7, max_size: int = 12
    ) -> int:
        """Compute a scaled font size for a tag chip based on its quantity."""
        if qty == 0:
            return max(min_size - 2, 5)
        if maximum_qty == 0:
            return min_size
        size = round(min_size + (max_size - min_size) * sqrt(qty / maximum_qty))
        return max(size, min_size)
