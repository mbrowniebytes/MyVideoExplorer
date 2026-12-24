from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QLabel,
    QLayout,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info_section.media_info_section_definitions import (
    MEDIA_INFO_SECTION_ACTORS,
    MEDIA_INFO_SECTION_AUDIOS,
    MEDIA_INFO_SECTION_COMMON,
    MEDIA_INFO_SECTION_IDS,
    MEDIA_INFO_SECTION_PLOT,
    MEDIA_INFO_SECTION_SUBTITLES,
    MEDIA_INFO_SECTION_VIDEOS,
)
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class MediaInfoScrollContentWidget(QWidget, ThemableMixin):
    def __init__(
        self, log_util: LogUtil, lang: LangEn, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.log_util = log_util
        self.lang = lang
        self._ui_utils = UIUtils()

        self.section_widgets_by_id: dict[str, QWidget] = {}
        self._empty_nfo_placeholder_label: QLabel | None = None

        self.content_container_widget = QWidget(self)
        self.content_container_widget.setStyleSheet(APP_THEME.container_qss())

        self.section_layout = QVBoxLayout(self.content_container_widget)
        self.section_layout.setContentsMargins(0, 0, 0, 0)
        self.section_layout.setSpacing(4)
        self.section_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidget(self.content_container_widget)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )

        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(0, 0, 0, 0)
        self.outer_layout.addWidget(self.scroll_area)

    def add_section_if_missing(self, section_id: str, section_widget: QWidget) -> None:
        self._remove_empty_nfo_placeholder()
        if section_id in self.section_widgets_by_id:
            return

        self.section_widgets_by_id[section_id] = section_widget
        section_stretch = 1 if section_id == MEDIA_INFO_SECTION_ACTORS else 0
        self.section_layout.addWidget(section_widget, section_stretch)

    def remove_section_if_present(self, section_id: str) -> None:
        section_widget = self.section_widgets_by_id.pop(section_id, None)
        if section_widget is None:
            return

        self.section_layout.removeWidget(section_widget)
        section_widget.setParent(None)

    def toggle_section_visibility(self, section_id: str) -> bool | None:
        section_widget = self.section_widgets_by_id.get(section_id)
        if section_widget is None:
            return None

        next_visibility = section_widget.isHidden()
        section_widget.setVisible(next_visibility)
        return next_visibility

    def clear_for_empty_nfo(self) -> None:
        self._remove_empty_nfo_placeholder()
        self._clear_layout_without_deleting_persistent_widgets(self.section_layout)
        self.section_widgets_by_id.clear()

        empty_nfo_text = self.lang.ui.media_info.empty_nfo
        self._empty_nfo_placeholder_label = QLabel(
            empty_nfo_text, parent=self.content_container_widget
        )
        self._empty_nfo_placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_nfo_placeholder_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self._empty_nfo_placeholder_label.setPixmap(QPixmap())
        self._empty_nfo_placeholder_label.setText(empty_nfo_text)

        self.section_layout.addWidget(self._empty_nfo_placeholder_label)

    def order_sections(self) -> None:
        while self.section_layout.count():
            self.section_layout.takeAt(0)

        ordered_section_ids = (
            MEDIA_INFO_SECTION_COMMON,
            MEDIA_INFO_SECTION_PLOT,
            MEDIA_INFO_SECTION_IDS,
            MEDIA_INFO_SECTION_VIDEOS,
            MEDIA_INFO_SECTION_AUDIOS,
            MEDIA_INFO_SECTION_SUBTITLES,
            MEDIA_INFO_SECTION_ACTORS,
        )
        for section_id in ordered_section_ids:
            section_widget = self.section_widgets_by_id.get(section_id)
            if section_widget is None:
                continue
            section_stretch = 1 if section_id == MEDIA_INFO_SECTION_ACTORS else 0
            self.section_layout.addWidget(section_widget, section_stretch)

        self.section_layout.addStretch()

    def apply_theme(self) -> None:
        super().apply_theme()

    def _clear_layout_without_deleting_persistent_widgets(
        self, layout: QLayout
    ) -> None:
        while layout.count():
            layout_item = layout.takeAt(0)
            if layout_item is None:
                continue
            layout_widget = layout_item.widget()
            child_layout = layout_item.layout()

            if layout_widget is not None:
                layout_widget.setParent(None)
            elif child_layout is not None:
                self._clear_layout_without_deleting_persistent_widgets(child_layout)

    def _remove_empty_nfo_placeholder(self) -> None:
        if self._empty_nfo_placeholder_label is None:
            return

        empty_nfo_placeholder_label = self._empty_nfo_placeholder_label
        self.section_layout.removeWidget(empty_nfo_placeholder_label)
        empty_nfo_placeholder_label.hide()
        empty_nfo_placeholder_label.setParent(None)
        empty_nfo_placeholder_label.deleteLater()
        self._empty_nfo_placeholder_label = None
