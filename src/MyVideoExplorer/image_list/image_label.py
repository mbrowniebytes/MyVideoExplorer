from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil


class ImageLabel(QLabel):
    wheel_step = Signal(object)
    context_menu_requested = Signal(object)
    double_click_requested = Signal(object)

    def __init__(
        self, log_util: LogUtil, text: str = "", parent: QWidget | None = None
    ) -> None:
        super().__init__(text, parent)
        self.log_util = log_util

        self.setFont(QFont(APP_THEME.font_family, max(1, APP_THEME.font_size - 2)))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setStyleSheet(APP_THEME.label_qss())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def wheelEvent(self, event) -> None:
        delta_y = event.angleDelta().y()
        if delta_y == 0:
            super().wheelEvent(event)
            return

        step = 1 if delta_y < 0 else -1
        payload = SignalPayload(
            data=step,
            sender=self.__class__.__name__,
            name="Wheel Step",
            description="Emitted when mouse wheel moves in ImageLabel.",
            flow=SignalFlow.USER_INPUT,
        )
        self.wheel_step.emit(payload)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            payload = SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Right Click",
                description="Emitted when right click in ImageLabel.",
                flow=SignalFlow.USER_INPUT,
            )
            self.context_menu_requested.emit(payload)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            payload = SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Double Click",
                description="Emitted when double click in ImageLabel.",
                flow=SignalFlow.USER_INPUT,
            )
            self.double_click_requested.emit(payload)
            event.accept()
            return

        super().mouseDoubleClickEvent(event)

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            APP_THEME.refresh_theme(self)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.setProperty("highlight", "true")
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.setProperty("highlight", "false")
        self.update()

    def paintEvent(self, event):
        try:
            super().paintEvent(event)
            if (
                self.property("highlight") == "true"
                and self.pixmap()
                and not self.pixmap().isNull()
            ):
                painter = QPainter(self)
                pixmap = self.pixmap()
                pixmap_size = pixmap.size()
                label_size = self.size()

                x = (label_size.width() - pixmap_size.width()) // 2
                y = (label_size.height() - pixmap_size.height()) // 2
                rect = QRect(x, y, pixmap_size.width(), pixmap_size.height())

                pen = QPen(
                    QColor(APP_THEME.config.color_interaction_pixmap),
                    APP_THEME.config.size_interaction_pixmap,
                )
                painter.setPen(pen)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.drawRoundedRect(
                    rect,
                    APP_THEME.config.size_border_radius_standard,
                    APP_THEME.config.size_border_radius_standard,
                )
                painter.setOpacity(0.5)
        except Exception as e:
            if self.log_util:
                self.log_util.error(f"Error in paintEvent: {e!s}")
            raise
