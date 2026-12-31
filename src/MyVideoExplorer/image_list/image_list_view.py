from __future__ import annotations

import pathlib
from typing import cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QImage
from PySide6.QtWidgets import (
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.image_list.image_preview_widget import ImagePreviewWidget
from MyVideoExplorer.image_list.image_title_widget import ImageTitleWidget
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.theme.manager import get_active_theme_manager
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.text.str_util import StrUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class ImageListView(QWidget, ThemableMixin):
    """
    View for displaying an image and its related metadata.
    """

    wheel_step = Signal(object)
    context_menu_requested = Signal(object)
    double_click_requested = Signal(object)
    play_video_requested = Signal(object)

    def __init__(
        self,
        str_util: StrUtil,
        media_info_side_view: MediaInfoSideView,
        file_list: FileList,
        log_util: LogUtil,
        lang: LangEn | None = None,
    ) -> None:
        super().__init__()
        self.log_util = log_util
        self.str_util = str_util
        self.media_info_side_view = media_info_side_view
        self.file_list = file_list
        self.lang = lang or LangEn()
        self._ui_utils = UIUtils()

        self.title_widget = ImageTitleWidget(log_util, parent=self, lang=self.lang)
        self.preview_widget = ImagePreviewWidget(log_util, parent=self, lang=self.lang)
        self.plot_text = self.media_info_side_view.get_plot_section().get_plot_text()
        self._is_built = False

    def build(self) -> ImageListView:
        """
        Builds the UI components of the view.
        """
        if self._is_built:
            return self

        self._build_ui()
        self._is_built = True
        return self

    def _handle_wheel_step(self, payload: SignalPayload) -> None:
        step = payload.data
        new_payload = SignalPayload(
            data=step,
            sender=self.__class__.__name__,
            name="Wheel Step",
            description="Emitted when mouse wheel moves in ImageListView.",
            flow=SignalFlow.USER_INPUT,
        )
        self.wheel_step.emit(new_payload)
        self.log_util.debug(f"wheel_step emitted with: {step}")

    def _handle_right_click(self, payload: SignalPayload) -> None:
        new_payload = SignalPayload(
            data=None,
            sender=self.__class__.__name__,
            name="Context Menu Requested",
            description="Emitted when right click in ImageListView.",
            flow=SignalFlow.USER_INPUT,
        )
        self.context_menu_requested.emit(new_payload)
        self.log_util.debug("context_menu_requested emitted")

    def _handle_double_click(self, payload: SignalPayload) -> None:
        new_payload = SignalPayload(
            data=None,
            sender=self.__class__.__name__,
            name="Double Click Requested",
            description="Emitted when double click in ImageListView.",
            flow=SignalFlow.USER_INPUT,
        )
        self.double_click_requested.emit(new_payload)
        self.log_util.debug("double_click_requested emitted")

    def _build_ui(self) -> None:
        self.title_widget.play_video_requested.connect(self.play_video_requested)
        self.preview_widget.wheel_step.connect(self._handle_wheel_step)
        self.preview_widget.context_menu_requested.connect(self._handle_right_click)
        self.preview_widget.double_click_requested.connect(self._handle_double_click)

        self.content_container = QWidget(self)
        self.content_container.setStyleSheet(APP_THEME.container_qss())
        self.content_container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        main_layout = self._ui_utils.apply_compact_layout(
            self.content_container, QVBoxLayout
        )

        main_layout.addWidget(self.title_widget)

        preview_and_info_widget = QWidget(self)
        top_content_layout = cast(
            QHBoxLayout,
            self._ui_utils.apply_compact_layout(preview_and_info_widget, QHBoxLayout),
        )
        top_content_layout.addWidget(self.preview_widget, 2)
        top_content_layout.addWidget(self.media_info_side_view)

        main_layout.addWidget(preview_and_info_widget)
        main_layout.addWidget(self.file_list.build())
        main_layout.addWidget(self.plot_text)

        root_layout = cast(
            QVBoxLayout, self._ui_utils.apply_compact_layout(self, QVBoxLayout)
        )
        root_layout.addWidget(self.content_container)
        root_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.setMinimumSize(300, 200)

    def build_nfo(self, nfo: dict | None) -> None:
        self.media_info_side_view.build_nfo(nfo)
        self.preview_widget.resize_pixmap()

    def clear_nfo(self) -> None:
        self.media_info_side_view.clear_nfo()

    def resize_pixmap(self) -> None:
        if self.preview_widget:
            self.preview_widget.resize_pixmap()

    def show_loading_state(self, message: str = "") -> None:
        if self.preview_widget:
            self.preview_widget.show_loading_state(message)

    def show_empty_state(self, message: str = "") -> None:
        self.title_widget.update_title("")
        if self.preview_widget:
            self.preview_widget.show_empty_state(message)
        self.clear_nfo()

    def load_pixmap(self, image_path: str | None) -> None:
        if self.preview_widget is None:
            return

        if image_path is None:
            self.title_widget.update_title("")
            self.preview_widget.load_pixmap(None)
            self.clear_nfo()
            return

        media_folder = pathlib.Path(image_path).parent.name
        self.title_widget.update_title(media_folder)
        self.preview_widget.load_pixmap(image_path)

    def load_qimage(self, image_path: str, image_data: QImage | None) -> None:
        if self.preview_widget is None:
            return

        media_folder = pathlib.Path(image_path).parent.name
        self.title_widget.update_title(media_folder)
        self.preview_widget.load_qimage(image_data)

    def apply_theme(self) -> None:
        manager = get_active_theme_manager()
        config = manager.config if manager is not None else APP_THEME.config
        font = QFont(config.font_family_default, config.font_size_base)
        font.setPixelSize(config.font_size_base)
        self.setFont(font)
