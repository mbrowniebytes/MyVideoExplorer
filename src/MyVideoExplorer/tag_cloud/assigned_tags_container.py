from __future__ import annotations

from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import QSizePolicy, QWidget

from MyVideoExplorer.widgets.layouts.flow_layout import FlowLayout


class AssignedTagsContainer(QWidget):
    """Container for assigned tags that wraps items in a flow layout and dynamically expands in height."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.flow_layout = FlowLayout(self, spacing=4)
        self.flow_layout.setContentsMargins(0, 0, 0, 0)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return max(self.flow_layout.heightForWidth(width), 24)

    def sizeHint(self) -> QSize:
        w = self.width()
        parent = self.parentWidget()
        if w <= 50 and parent is not None:
            w = parent.width() - 20
        if w <= 50:
            w = 400
        h = self.flow_layout.heightForWidth(w)
        return QSize(w, max(h, 24))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def relayout(self) -> None:
        w = self.width()
        parent = self.parentWidget()
        if w <= 50 and parent is not None:
            w = parent.width() - 20
        if w <= 50:
            w = 400
        h = self.flow_layout.heightForWidth(w)
        self.flow_layout.setGeometry(QRect(0, 0, max(w, 50), max(h, 24)))
        self.updateGeometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.flow_layout.setGeometry(self.rect())
