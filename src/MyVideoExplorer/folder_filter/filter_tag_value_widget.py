from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QSizePolicy, QWidget

if TYPE_CHECKING:
    from MyVideoExplorer.folder_filter.folder_filter_table import FolderFilterTable

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.tag_cloud.tag_button import TagButton
from MyVideoExplorer.tag_cloud.tag_util import get_contrast_text_color
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filtering.filter_criteria_value import (
    TAG_MATCH_ANY_SUBSTRING,
    encode_tag_filter_value,
)
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton
from MyVideoExplorer.widgets.layouts.flow_layout import FlowLayout


class FilterTagValueWidget(QWidget):
    """
    Inline tag cloud widget used in FolderFilterTable value cells for Tag filter type.
    Displays selected tags as pills and provides inline add/remove in editable mode.
    """

    def __init__(
        self,
        table: FolderFilterTable,
        readonly: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or table)
        self.table = table
        self.readonly = readonly
        self._tags: list[str] = []
        self.match_mode = TAG_MATCH_ANY_SUBSTRING
        self._layout = FlowLayout(self, spacing=4)
        self._layout.setContentsMargins(4, 3, 4, 3)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding
        )

    @property
    def row(self) -> int:
        for r in range(self.table.rowCount()):
            if self.table.cellWidget(r, 1) is self:
                return r
        return -1

    @property
    def lang(self) -> LangEn:
        """Delegate lang access to the parent table."""
        return self.table.lang

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._layout.heightForWidth(width)

    def sizeHint(self) -> QSize:
        w = 0
        if self.table is not None:
            w = self.table.columnWidth(1)
            if self.table.viewport().width() > 100:
                calc_w = (
                    self.table.viewport().width()
                    - self.table.columnWidth(0)
                    - (self.table.columnWidth(2) if not self.readonly else 0)
                )
                if calc_w > 50:
                    w = calc_w
        if w <= 50:
            w = self.width()
        if w <= 50:
            w = 200
        h = self._layout.heightForWidth(w)
        return QSize(w, max(h, 28))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout.setGeometry(self.rect())
        r = self.row
        if r >= 0 and self.table is not None:
            target_h = max(self.sizeHint().height(), 32)
            if self.table.rowHeight(r) != target_h:
                self.table.setRowHeight(r, target_h)
                self.table._update_height()

    def get_tags(self) -> list[str]:
        return list(self._tags)

    def set_tags(self, tags: list[str]) -> None:
        seen = set()
        cleaned: list[str] = []
        for t in tags:
            s = str(t).strip()
            if (
                s
                and s != self.lang.ui.folder_filter.select_tag_placeholder
                and s.casefold() not in seen
            ):
                seen.add(s.casefold())
                cleaned.append(s)
        self._tags = cleaned
        self.refresh()
        r = self.row
        if r >= 0:
            target_h = max(self.sizeHint().height(), 32)
            self.table.setRowHeight(r, target_h)
            self.table._update_height()
            self._layout.setGeometry(self.rect())

    def add_tag(self, tag: str, emit_signal: bool = True) -> None:
        s = str(tag).strip()
        if not s or s == self.lang.ui.folder_filter.select_tag_placeholder:
            return
        if s.casefold() not in {t.casefold() for t in self._tags}:
            self._tags.append(s)
            self.refresh()
            r = self.row
            if r >= 0:
                target_h = max(self.sizeHint().height(), 32)
                self.table.setRowHeight(r, target_h)
                self.table._update_height()
                self._layout.setGeometry(self.rect())
                if emit_signal:
                    self.table.cellChanged.emit(r, 1)

    def remove_tag(self, tag: str) -> None:
        self._tags = [t for t in self._tags if t.casefold() != tag.casefold()]
        self.refresh()
        r = self.row
        if r >= 0:
            target_h = max(self.sizeHint().height(), 32)
            self.table.setRowHeight(r, target_h)
            self.table._update_height()
            self._layout.setGeometry(self.rect())
            self.table.cellChanged.emit(r, 1)

    def open_picker(self) -> None:
        self.table._open_tag_picker(self, self)

    def refresh(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        for tag in self._tags:
            color, count = self.table._get_tag_info(tag)
            btn = TagButton(self) if self.readonly else DelayedDeleteButton(self)
            btn.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 6))
            if self.readonly:
                btn.setText(f"{tag} ({count})")
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
                btn.setToolTip(tag)
                btn.setCursor(Qt.CursorShape.ArrowCursor)
            else:
                btn.setText(f"{tag} ({count})")
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
                btn.setToolTip(
                    self.lang.ui.folder_filter.remove_tag_tooltip.format(tag=tag)
                )
                if not self.readonly:
                    btn.setCursor(Qt.CursorShape.ArrowCursor)
                btn.clicked.connect(lambda _, t=tag: self.remove_tag(t))

            btn.setStyleSheet(
                f"QToolButton {{ color: {get_contrast_text_color(color)}; "
                f"background-color: {color}; border-radius: 4px; padding: 2px 6px; font-weight: bold; border: 0; }}"
            )
            btn.show()
            self._layout.addWidget(btn)

        if not self.readonly:
            add_btn = ActionButton(
                self,
                icon_name="fa6s.tag",
                tooltip=self.lang.ui.folder_filter.add_tag_tooltip,
                icon_size=12,
            )
            add_btn.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 6))
            add_btn.clicked.connect(self.open_picker)
            add_btn.show()
            self._layout.addWidget(add_btn)

        r = self.row
        if r >= 0:
            item = self.table.item(r, 1)
            if item is not None:
                signals_were_blocked = self.table.blockSignals(True)
                try:
                    item.setText("")
                    item.setData(
                        Qt.ItemDataRole.UserRole,
                        encode_tag_filter_value(self._tags, self.match_mode),
                    )
                finally:
                    self.table.blockSignals(signals_were_blocked)

        target_w = self.width()
        if target_w <= 50 and self.table is not None:
            target_w = self.sizeHint().width()
        target_h = max(self.sizeHint().height(), 32)
        self._layout.setGeometry(QRect(0, 0, max(target_w, 50), target_h))
