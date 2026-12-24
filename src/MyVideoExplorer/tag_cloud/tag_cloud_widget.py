from __future__ import annotations

from math import sqrt
from typing import Any

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QColorDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.db.models.tag_item import TagItem
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.tag_cloud.tag_button import TagButton
from MyVideoExplorer.tag_cloud.tag_cloud_sort_model import (
    TAG_CLOUD_SORT_NAME as _TAG_CLOUD_SORT_NAME,
)
from MyVideoExplorer.tag_cloud.tag_cloud_sort_model import (
    TAG_CLOUD_SORT_QUANTITY as _TAG_CLOUD_SORT_QUANTITY,
)
from MyVideoExplorer.tag_cloud.tag_cloud_sort_model import (
    connect_tag_cloud_sort_mode_changed,
    get_tag_cloud_sort_mode,
    set_tag_cloud_sort_mode,
)
from MyVideoExplorer.tag_cloud.tag_util import (
    get_contrast_text_color,
    style_painter_button,
    validate_tag_name,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox
from MyVideoExplorer.widgets.labels.name_widget import NameWidget
from MyVideoExplorer.widgets.layouts.flow_layout import FlowLayout


class TagCloudWidget(QWidget):
    """Reusable tag cloud with filtering, sorting, selection, and optional editing."""

    changed = Signal()
    tag_selected = Signal(str, bool)
    tag_added = Signal(object)
    tag_edited = Signal(str, object)
    tag_deleted = Signal(str)
    tag_color_changed = Signal(str, str)
    tag_search_requested = Signal(str)

    SORT_NAME = _TAG_CLOUD_SORT_NAME
    SORT_QUANTITY = _TAG_CLOUD_SORT_QUANTITY
    MIN_FONT_SIZE = 10
    MAX_FONT_SIZE = 24

    def __init__(
        self,
        tags: list[dict[str, Any] | TagItem] | None = None,
        *,
        editable: bool = False,
        selectable: bool = False,
        color_editable: bool = False,
        deletable: bool = False,
        show_search_button: bool = False,
        show_add_button: bool = False,
        confirm_delete_at_count: int | None = None,
        min_font_size: int = 10,
        max_font_size: int = 24,
        lang: LangEn | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.lang = lang or LangEn()
        self.editable = editable
        self.selectable = selectable
        self.color_editable = color_editable
        self.deletable = deletable
        self.show_search_button = show_search_button
        self.show_add_button = show_add_button
        if confirm_delete_at_count is not None and confirm_delete_at_count < 1:
            raise ValueError("confirm_delete_at_count must be positive.")
        self.confirm_delete_at_count = confirm_delete_at_count
        self.min_font_size = min_font_size
        self.max_font_size = max_font_size
        self._tags: list[dict[str, Any]] = []
        self._selected_tags: set[str] = set()
        self._tag_widgets: list[tuple[dict[str, Any], QWidget]] = []
        self._chip_widgets: dict[str, tuple[dict[str, Any], QWidget]] = {}
        self._editor_state_for_refresh: dict[str, Any] | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        self.filter_edit = QLineEdit(self)
        self.filter_edit.setPlaceholderText(
            self.lang.ui.tag_cloud.search_tags_placeholder
        )
        self.sort_combo = SelectComboBox(self)
        self.sort_combo.addItem(
            self.lang.ui.tag_cloud.sort_by_name, self.SORT_NAME
        )
        self.sort_combo.addItem(
            self.lang.ui.tag_cloud.sort_by_quantity, self.SORT_QUANTITY
        )
        self.sort_combo.setCurrentIndex(
            self.sort_combo.findData(get_tag_cloud_sort_mode())
        )
        controls.addWidget(self.filter_edit, 1)
        controls.addWidget(QLabel(self.lang.ui.tag_cloud.sort_label, self))
        controls.addWidget(self.sort_combo)
        if self.show_add_button:
            self.add_tag_button = ActionButton(
                self,
                icon_name="fa6s.circle-plus",
                tooltip=self.lang.ui.tag_cloud.add_new_tag,
            )
            self.add_tag_button.setObjectName("add_tag_button")
            self.add_tag_button.clicked.connect(self._begin_add_tag)
            controls.addWidget(self.add_tag_button)
        self._extra_controls = controls
        layout.addLayout(controls)

        self.operation_status_label = QLabel(self)
        self.operation_status_label.setWordWrap(True)
        self.operation_status_label.hide()
        layout.addWidget(self.operation_status_label)

        self.cloud_container = QWidget(self)
        self.cloud_layout = FlowLayout(self.cloud_container)
        self.cloud_container.setLayout(self.cloud_layout)
        layout.addWidget(self.cloud_container)

        self.filter_edit.textChanged.connect(self.refresh)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_changed)
        connect_tag_cloud_sort_mode_changed(self._on_global_sort_mode_changed)
        self.set_tags(tags or [])

    def add_control_widget(self, widget: QWidget) -> None:
        """Add a widget to the controls row, after the existing controls."""
        self._extra_controls.addWidget(widget)

    @property
    def tags(self) -> list[dict[str, Any]]:
        return [dict(tag) for tag in self._tags]

    @property
    def selected_tags(self) -> list[str]:
        return [
            tag["tag"]
            for tag in self._tags
            if tag["tag"].casefold() in self._selected_tags
        ]

    def set_selected_tags(self, selected_tags: list[str]) -> None:
        self._selected_tags = {tag.casefold() for tag in selected_tags}
        self.refresh()

    def set_tags(
        self,
        tags: list[dict[str, Any] | TagItem],
        *,
        preserve_editor: bool = True,
    ) -> None:
        current_editor_state = self._get_editor_state()
        editor_state = current_editor_state if preserve_editor else None
        existing_tags = {tag["tag"].casefold(): tag for tag in self._tags}
        normalized: list[dict[str, Any]] = []
        for item in tags:
            if isinstance(item, TagItem):
                tag_dict = item.to_dict()
            elif isinstance(item, dict):
                tag_dict = item
            else:
                continue
            tag_name = str(tag_dict.get("tag", "")).strip()
            if tag_name:
                normalized_tag = {
                    "tag": tag_name,
                    "color": str(tag_dict.get("color", "#808080")),
                    "qty": max(0, int(tag_dict.get("qty", 0) or 0)),
                }
                current_tag = existing_tags.get(tag_name.casefold())
                normalized.append(
                    current_tag if current_tag == normalized_tag else normalized_tag
                )
        if editor_state is not None and not self._editor_is_still_valid(
            editor_state, normalized
        ):
            editor_state = None
        editor_invalidated = current_editor_state is not None and editor_state is None
        self._editor_state_for_refresh = editor_state
        self._tags = normalized
        self._selected_tags.intersection_update(
            tag["tag"].casefold() for tag in normalized
        )
        self.refresh(preserve_editor=preserve_editor and not editor_invalidated)

    def report_operation_error(self, message: str) -> None:
        self.operation_status_label.setText(
            message or self.lang.ui.tag_cloud.tag_change_save_error
        )
        self.operation_status_label.show()

    def clear_operation_error(self) -> None:
        self.operation_status_label.clear()
        self.operation_status_label.hide()

    def _get_editor_state(self) -> dict[str, Any] | None:
        for tag, chip in self._tag_widgets:
            name_edit = chip.findChild(QLineEdit, "edit_tag_name")
            if name_edit is None:
                continue
            color_button = chip.findChild(QToolButton, "edit_tag_color_inline")
            return {
                "tag_name": tag["tag"],
                "original_color": tag["color"],
                "text": name_edit.text(),
                "color": (
                    str(color_button.property("tag_color"))
                    if color_button is not None
                    else tag["color"]
                ),
            }
        return None

    @staticmethod
    def _editor_is_still_valid(
        editor_state: dict[str, Any], tags: list[dict[str, Any]]
    ) -> bool:
        tag_name = editor_state["tag_name"]
        if not tag_name:
            proposed_name = str(editor_state["text"]).strip().casefold()
            return not any(tag["tag"].casefold() == proposed_name for tag in tags)
        current_tag = next(
            (tag for tag in tags if tag["tag"].casefold() == tag_name.casefold()),
            None,
        )
        return (
            current_tag is not None
            and current_tag["color"] == editor_state["original_color"]
        )

    def _begin_add_tag(self) -> None:
        for tag, chip in self._tag_widgets:
            name_edit = chip.findChild(QLineEdit, "edit_tag_name")
            if not tag["tag"] and name_edit is not None:
                name_edit.setFocus()
                return

        tag: dict[str, Any] = {"tag": "", "color": "#808080", "qty": 0}
        chip = self._make_chip(tag, 0)
        self._chip_widgets[""] = (tag, chip)
        self.cloud_layout.addWidget(chip)
        self._tag_widgets.append((tag, chip))
        chip.show()
        self._edit_chip(chip, tag, is_new=True)

    def refresh(self, *, preserve_editor: bool = True) -> None:
        editor_state = self._editor_state_for_refresh
        if editor_state is None and preserve_editor:
            editor_state = self._get_editor_state()
        self._editor_state_for_refresh = None

        while self.cloud_layout.count():
            item = self.cloud_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()

        tags_by_key = {tag["tag"].casefold(): tag for tag in self._tags}
        valid_keys = set(tags_by_key)
        for key, (cached_tag, chip) in list(self._chip_widgets.items()):
            current_tag = tags_by_key.get(key)
            if key not in valid_keys or current_tag is not cached_tag:
                self._chip_widgets.pop(key)
                chip.setParent(None)
                chip.deleteLater()
        if not preserve_editor:
            for key, (_tag, chip) in list(self._chip_widgets.items()):
                if chip.findChild(QLineEdit, "edit_tag_name") is not None:
                    self._chip_widgets.pop(key)
                    chip.setParent(None)
                    chip.deleteLater()

        query = self.filter_edit.text().strip().casefold()
        tags = [tag for tag in self._tags if query in tag["tag"].casefold()]
        if self.sort_combo.currentData() == self.SORT_QUANTITY:
            tags.sort(key=lambda tag: (-tag["qty"], tag["tag"].casefold()))
        else:
            tags.sort(key=lambda tag: tag["tag"].casefold())

        maximum_qty = max((tag["qty"] for tag in self._tags), default=0)
        self._tag_widgets = []
        for tag in tags:
            key = tag["tag"].casefold()
            cached = self._chip_widgets.get(key)
            if cached is None or cached[0] is not tag:
                chip = self._make_chip(tag, maximum_qty)
                self._chip_widgets[key] = (tag, chip)
            else:
                chip = cached[1]
            self._update_chip_presentation(chip, tag, maximum_qty)
            chip.show()
            self.cloud_layout.addWidget(chip)
            self._tag_widgets.append((tag, chip))

        if editor_state is not None:
            editing_tag = None
            if editor_state["tag_name"]:
                editing_tag = next(
                    (
                        tag
                        for tag in self._tags
                        if tag["tag"].casefold() == editor_state["tag_name"].casefold()
                    ),
                    None,
                )
            else:
                editing_tag = {
                    "tag": "",
                    "color": editor_state["color"],
                    "qty": 0,
                }
            if editing_tag is not None:
                editing_chip = next(
                    (
                        chip
                        for current_tag, chip in self._tag_widgets
                        if current_tag is editing_tag
                    ),
                    None,
                )
                if editing_chip is None:
                    key = str(editing_tag["tag"]).casefold()
                    cached = self._chip_widgets.get(key)
                    if cached is None or cached[0] is not editing_tag:
                        editing_chip = self._make_chip(editing_tag, maximum_qty)
                        self._chip_widgets[key] = (editing_tag, editing_chip)
                    else:
                        editing_chip = cached[1]
                    self.cloud_layout.addWidget(editing_chip)
                    self._tag_widgets.append((editing_tag, editing_chip))
                if editing_chip.findChild(QLineEdit, "edit_tag_name") is None:
                    self._edit_chip(
                        editing_chip,
                        editing_tag,
                        is_new=not bool(editor_state["tag_name"]),
                        editor_state=editor_state,
                    )

        target_w = self.cloud_container.width()
        parent = self.parentWidget()
        if target_w <= 50 and parent is not None:
            target_w = parent.width()
        if target_w <= 50:
            target_w = 400
        target_h = self.cloud_layout.heightForWidth(max(target_w, 50))
        self.cloud_layout.setGeometry(QRect(0, 0, max(target_w, 50), max(target_h, 30)))
        self.cloud_container.updateGeometry()

    def _compute_chip_min_height(self, font_size: int) -> int:
        """Compute the minimum height for a tag chip based on its font size.

        The height scales with font size to make higher-quantity tags visibly
        larger. A base padding of 12 pixels (6 top + 6 bottom) is added around
        the font size, plus the font size itself for the text line.
        """
        return font_size + 12

    def _chip_font_size(self, tag: dict[str, Any], maximum_qty: int) -> int:
        if tag["qty"] == 0:
            return max(self.min_font_size - 2, 6)
        if maximum_qty:
            size = round(
                self.min_font_size
                + (self.max_font_size - self.min_font_size)
                * sqrt(tag["qty"] / maximum_qty)
            )
            return max(size, self.min_font_size)
        return self.min_font_size

    def _update_chip_presentation(
        self, chip: QWidget, tag: dict[str, Any], maximum_qty: int
    ) -> None:
        label = chip.findChild(TagButton)
        if label is None:
            return
        size = self._chip_font_size(tag, maximum_qty)
        label.setText(f"{tag['tag']} ({tag['qty']})")
        label.setChecked(tag["tag"].casefold() in self._selected_tags)
        label.setFont(QFont(self.font().family(), size))
        label.setStyleSheet(
            APP_THEME.colored_button_qss(
                tag["color"], radius=5, padding="3px 5px", bold=False
            )
        )
        min_height = self._compute_chip_min_height(size)
        chip.setMinimumHeight(min_height)
        label.setMinimumHeight(min_height)

    def _make_chip(self, tag: dict[str, Any], maximum_qty: int) -> QWidget:
        chip = QWidget(self.cloud_container)
        layout = QHBoxLayout(chip)
        layout.setContentsMargins(8, 3, 8, 3)
        layout.setSpacing(5)

        size = self._chip_font_size(tag, maximum_qty)
        label = TagButton(chip)
        label.setText(f"{tag['tag']} ({tag['qty']})")
        label.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        label.setCheckable(self.selectable)
        label.setChecked(tag["tag"].casefold() in self._selected_tags)
        if self.selectable:
            label.setCursor(Qt.CursorShape.PointingHandCursor)
        label.setFont(QFont(self.font().family(), size))
        label.setStyleSheet(
            APP_THEME.colored_button_qss(
                tag["color"], radius=5, padding="3px 5px", bold=False
            )
        )

        # Scale the chip widget's minimum height based on quantity
        min_h = self._compute_chip_min_height(size)
        chip.setMinimumHeight(min_h)
        label.setMinimumHeight(min_h)

        label.clicked.connect(
            lambda checked=False, name=tag["tag"]: self._on_tag_selected(name, checked)
        )
        if self.editable:
            label.setToolTip(
                self.lang.ui.tag_cloud.edit_tag_named_tooltip.format(
                    tag=tag["tag"]
                )
            )
            label.double_clicked.connect(lambda: self._edit_chip(chip, tag))
        layout.addWidget(label)

        if self.color_editable and not self.editable:
            color_button = ActionButton(
                chip,
                icon_name="fa6s.palette",
                icon_color=self._text_color(tag["color"]),
                tooltip=self.lang.ui.tag_cloud.change_color_tooltip.format(
                    tag=tag["tag"]
                ),
                icon_size=14,
            )
            color_button.setProperty("tag_color", tag["color"])
            color_button.setFixedSize(24, 24)
            self._style_painter_button(color_button, tag["color"])
            color_button.clicked.connect(
                lambda checked=False, button=color_button, tag_data=tag: (
                    self._choose_tag_color(button, tag_data)
                )
            )
            layout.addWidget(color_button)

        if self.editable:
            edit_color_button = ActionButton(
                chip,
                icon_name="fa6s.palette",
                icon_color=self._text_color(tag["color"]),
                tooltip=self.lang.ui.tag_cloud.change_color_tooltip.format(
                    tag=tag["tag"]
                ),
                icon_size=14,
            )
            edit_color_button.setProperty("tag_color", tag["color"])
            edit_color_button.setObjectName("edit_tag_color")
            self._style_painter_button(edit_color_button, tag["color"])
            edit_color_button.clicked.connect(
                lambda checked=False, button=edit_color_button, tag_data=tag: (
                    self._choose_tag_color(button, tag_data)
                )
            )
            layout.addWidget(edit_color_button)

        if self.show_search_button:
            search_button = ActionButton(
                chip,
                icon_name="fa6s.magnifying-glass",
                tooltip=self.lang.ui.tag_cloud.search_tag_tooltip.format(
                    tag=tag["tag"]
                ),
                icon_size=14,
            )
            search_button.setObjectName("search_tag")
            search_button.setProperty("preserve_custom_style", True)
            search_button.setFixedSize(22, 22)
            search_button.setStyleSheet(APP_THEME.transparent_icon_button_qss())
            search_button.clicked.connect(
                lambda checked=False, name=tag["tag"]: self.tag_search_requested.emit(
                    name
                )
            )
            layout.addWidget(search_button)

        if self.deletable:
            confirm_title = None
            confirm_message = None
            if (
                self.confirm_delete_at_count is not None
                and tag["qty"] >= self.confirm_delete_at_count
            ):
                confirm_title = self.lang.ui.tag_cloud.delete_tag_confirmation_title
                confirm_message = (
                    self.lang.ui.tag_cloud.delete_tag_confirmation_message.format(
                        tag=tag["tag"], count=tag["qty"]
                    )
                )
            delete_button = DelayedDeleteButton(
                chip,
                confirmation_title=confirm_title,
                confirmation_message=confirm_message,
            )
            delete_button.setProperty("preserve_custom_style", True)
            delete_button.setIconSize(QSize(14, 14))
            delete_button.setFixedSize(22, 22)
            delete_button.setAutoRaise(True)
            delete_button.setStyleSheet(
                APP_THEME.transparent_icon_button_qss(border=False)
            )
            delete_button.setToolTip(
                self.lang.ui.tag_cloud.delete_tag_tooltip.format(tag=tag["tag"])
            )
            delete_button.clicked.connect(
                lambda checked=False, name=tag["tag"]: self._delete_tag(name)
            )
            layout.addWidget(delete_button)
        return chip

    def _edit_chip(
        self,
        chip: QWidget,
        tag: dict[str, Any],
        *,
        is_new: bool = False,
        editor_state: dict[str, Any] | None = None,
    ) -> None:
        layout = chip.layout()
        if layout is None:
            raise RuntimeError("Tag chip is missing its layout.")
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        name_edit = NameWidget(chip)
        name_edit.setObjectName("edit_tag_name")
        name_edit.setText(
            str(editor_state["text"]) if editor_state is not None else tag["tag"]
        )
        name_edit.setMinimumWidth(100)
        edit_color = (
            str(editor_state["color"]) if editor_state is not None else tag["color"]
        )
        color_button = ActionButton(
            chip,
            icon_name="fa6s.palette",
            icon_color=self._text_color(edit_color),
            tooltip=self.lang.ui.tag_cloud.choose_color_tooltip,
            icon_size=14,
        )
        color_button.setProperty("tag_color", edit_color)
        color_button.setObjectName("edit_tag_color_inline")
        color_button.setFixedSize(22, 22)
        self._style_painter_button(color_button, edit_color)
        color_button.clicked.connect(
            lambda checked=False, button=color_button: self._choose_color(button)
        )
        save_button = ActionButton(
            chip,
            icon_name="fa6s.floppy-disk",
            tooltip=self.lang.ui.tag_cloud.save_tag_tooltip,
            icon_size=14,
        )
        save_button.setObjectName("save_tag_edit")
        save_button.setEnabled(bool(name_edit.text().strip()))
        cancel_button = ActionButton(
            chip,
            icon_name="fa6s.xmark",
            tooltip=self.lang.ui.tag_cloud.cancel_editing_tooltip,
            icon_size=14,
        )

        layout.addWidget(name_edit)
        layout.addWidget(color_button)
        layout.addWidget(save_button)
        layout.addWidget(cancel_button)

        save_button.clicked.connect(
            lambda checked=False: self._save_edit(
                tag, name_edit, color_button, chip, is_new=is_new
            )
        )
        name_edit.textChanged.connect(
            lambda text: save_button.setEnabled(bool(text.strip()))
        )
        cancel_button.clicked.connect(lambda: self.refresh(preserve_editor=False))
        if is_new:
            name_edit.setFocus()

    def _save_edit(
        self,
        tag: dict[str, Any],
        name_edit: NameWidget,
        color_button: QToolButton,
        chip: QWidget,
        *,
        is_new: bool = False,
    ) -> None:
        new_name = name_edit.text().strip()
        strings = self.lang.ui.tag_cloud
        is_valid, error_msg = validate_tag_name(
            new_name,
            empty_error=strings.empty_tag_name_error,
            invalid_error=strings.invalid_tag_name_error,
        )
        if not is_valid:
            self.report_operation_error(error_msg)
            name_edit.set_validation_error(error_msg)
            return

        if any(
            current is not tag and current["tag"].casefold() == new_name.casefold()
            for current in self._tags
        ):
            error = self.lang.ui.tag_cloud.unique_tag_name_error
            self.report_operation_error(error)
            name_edit.set_validation_error(error)
            return

        original_name = tag["tag"]
        updated_tag = {
            "tag": new_name,
            "color": str(color_button.property("tag_color")),
            "qty": tag.get("qty", 0),
        }
        if is_new:
            self.tag_added.emit(updated_tag)
        else:
            self.tag_edited.emit(original_name, updated_tag)

    def _choose_color(self, button: QToolButton) -> None:
        color = QColorDialog.getColor(
            QColor(str(button.property("tag_color"))),
            self,
            self.lang.ui.tag_cloud.choose_tag_color_title,
        )
        if not color.isValid():
            return
        button.setProperty("tag_color", color.name())
        button.setIcon(
            APP_THEME.icon("fa6s.palette", color=self._text_color(color.name()))
        )
        self._style_painter_button(button, color.name())

    def _choose_tag_color(self, button: QToolButton, tag: dict[str, Any]) -> None:
        color = QColorDialog.getColor(
            QColor(str(button.property("tag_color"))),
            self,
            self.lang.ui.tag_cloud.choose_tag_color_title,
        )
        if not color.isValid():
            return
        color_value = color.name()
        button.setProperty("tag_color", color_value)
        button.setIcon(
            APP_THEME.icon("fa6s.palette", color=self._text_color(color_value))
        )
        self._style_painter_button(button, color_value)
        self.tag_color_changed.emit(tag["tag"], color_value)

    def _style_painter_button(self, button: QToolButton, color: str) -> None:
        style_painter_button(button, color)

    def _delete_tag(self, tag_name: str) -> None:
        self.tag_deleted.emit(tag_name)

    def _on_tag_selected(self, tag_name: str, selected: bool) -> None:
        if selected:
            self._selected_tags.add(tag_name.casefold())
        else:
            self._selected_tags.discard(tag_name.casefold())
        self.tag_selected.emit(tag_name, selected)

    def _on_sort_changed(self, index: int) -> None:
        set_tag_cloud_sort_mode(self.sort_combo.itemData(index))

    def _on_global_sort_mode_changed(self, mode: str) -> None:
        if self.sort_combo.currentData() != mode:
            self.sort_combo.blockSignals(True)
            self.sort_combo.setCurrentIndex(self.sort_combo.findData(mode))
            self.sort_combo.blockSignals(False)
        self.refresh()

    @staticmethod
    def _text_color(color: str) -> str:
        return get_contrast_text_color(color)
