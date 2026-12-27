from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QVBoxLayout, QWidget

from MyVideoExplorer.image_list.image_label import ImageLabel
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class ImagePreviewWidget(QWidget, ThemableMixin):
    """
    Widget for previewing an image with automatic scaling and delayed rendering.
    """

    wheel_step = Signal(object)
    context_menu_requested = Signal(object)
    double_click_requested = Signal(object)

    def __init__(
        self,
        log_util: LogUtil,
        parent: QWidget | None = None,
        lang: LangEn | None = None,
    ) -> None:
        super().__init__(parent)
        self.log_util = log_util
        self.strings = (lang or LangEn()).ui.image_list
        self._ui_utils = UIUtils()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.apply_scaled_pixmap)
        self._pixmap: QPixmap | None = None

        self.image_label = ImageLabel(log_util, self.strings.no_image_found)
        self.image_label.wheel_step.connect(self.wheel_step.emit)
        self.image_label.context_menu_requested.connect(
            self.context_menu_requested.emit
        )
        self.image_label.double_click_requested.connect(
            self.double_click_requested.emit
        )

        layout = self._ui_utils.apply_compact_layout(self, QVBoxLayout)
        layout.addWidget(self.image_label)

    def load_pixmap(self, image_path: str | None) -> None:
        try:
            self.timer.stop()
            if image_path is None:
                self._reset_preview()
                return

            self._load_qimage(QImage(image_path))
        except Exception as e:
            if self.log_util:
                self.log_util.error(f"Error in load_pixmap: {e!s}")
            raise

    def load_qimage(self, image: QImage | None) -> None:
        try:
            self.timer.stop()
            if image is None:
                self._reset_preview()
                return
            self._load_qimage(image)
        except Exception as e:
            if self.log_util:
                self.log_util.error(f"Error in load_qimage: {e!s}")
            raise

    def _load_qimage(self, image: QImage) -> None:
        self._pixmap = QPixmap.fromImage(image)
        if self._pixmap.isNull():
            self._pixmap = None
            self.image_label.setPixmap(QPixmap())
            self.image_label.setStyleSheet(APP_THEME.label_qss())
            self.image_label.setText(self.strings.no_image_found)
            return

        self.image_label.setStyleSheet(APP_THEME.label_qss())
        self.image_label.setPixmap(QPixmap())
        self.image_label.setText("")
        self.resize_pixmap()

    def _reset_preview(self) -> None:
        self.timer.stop()
        self._pixmap = None
        self.image_label.setPixmap(QPixmap())
        self.image_label.setText(self.strings.no_image_found)

    def show_loading_state(self, message: str = "") -> None:
        self.timer.stop()
        self._pixmap = None
        self.image_label.setPixmap(QPixmap())
        text = self.strings.loading
        if message:
            text += f"\n\n{message}"
        self.image_label.setText(text)

    def show_empty_state(self, message: str = "") -> None:
        self.timer.stop()
        self._pixmap = None
        self.image_label.setPixmap(QPixmap())
        self.image_label.setText(message or self.strings.no_image_found)

    def resize_pixmap(self) -> None:
        if not self._pixmap or self._pixmap.isNull():
            return
        self.timer.stop()
        self.timer.start(100)

    def apply_scaled_pixmap(self) -> None:
        try:
            self.timer.stop()
            if not self._pixmap or self._pixmap.isNull():
                return

            target_size = self.image_label.size()
            if target_size.width() <= 0 or target_size.height() <= 0:
                return

            scaled = self._pixmap.scaled(
                target_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.image_label.setPixmap(scaled)
        except Exception as e:
            if self.log_util:
                self.log_util.error(f"Error in apply_scaled_pixmap: {e!s}")
            raise

    def apply_theme(self) -> None:
        super().apply_theme()
