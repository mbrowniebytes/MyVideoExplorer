from __future__ import annotations

from math import ceil

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QFont, QTextDocument
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil

PLOT_SECTION_OBJECT_NAME = "section_plot"
PLOT_SECTION_MINIMUM_EMPTY_HEIGHT = 40
PLOT_SECTION_MINIMUM_CONTENT_HEIGHT = 40
PLOT_SECTION_MAXIMUM_CONTENT_HEIGHT = 150


class MediaInfoPlotSection(QWidget, ThemableMixin):
    def __init__(
        self,
        lang: LangEn,
        log_util: LogUtil | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.log_util = log_util or LogUtil()
        self.lang = lang

        self._current_plot_text = ""

        self.plot_section_layout = QVBoxLayout(self)
        self.plot_content_layout = QHBoxLayout()

        self.plot_title_label = QLabel(self.lang.ui.media_info.plot_title, parent=self)
        self.plot_text_edit = QPlainTextEdit()
        self._plot_resize_timer = QTimer(self)
        self._plot_resize_timer.setSingleShot(True)
        self._plot_resize_timer.timeout.connect(self._update_plot_text_maximum_height)
        self.plot_text_edit.installEventFilter(self)

        self._configure_section_frame()
        self._configure_section_layout()
        self._configure_plot_title_label()
        self._configure_plot_text_edit()
        self._build_plot_content_layout()
        self._update_plot_text_maximum_height()

    def build(self, plot_text: str) -> None:
        if self._current_plot_text == plot_text:
            return

        self._current_plot_text = plot_text
        self.plot_text_edit.setPlainText(plot_text)
        self._update_plot_text_maximum_height()
        self.apply_theme()

    def get_plot_text(self) -> QPlainTextEdit:
        return self.plot_text_edit

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        font = QFont(APP_THEME.font_family, APP_THEME.font_size - 1)
        font.setPixelSize(APP_THEME.font_size - 1)

        self.plot_text_edit.setFont(font)
        self.plot_text_edit.document().setDefaultFont(font)
        self._update_plot_text_maximum_height()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.plot_text_edit and event.type() == QEvent.Type.Resize:
            self._plot_resize_timer.start(0)
        return super().eventFilter(watched, event)

    def _configure_section_frame(self) -> None:
        self.setObjectName(PLOT_SECTION_OBJECT_NAME)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def _configure_section_layout(self) -> None:
        self.plot_section_layout.setContentsMargins(0, 5, 0, 5)
        self.plot_section_layout.setSpacing(0)

    def _configure_plot_title_label(self) -> None:
        self.plot_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.plot_title_label.setWordWrap(False)
        self.plot_title_label.setStyleSheet(APP_THEME.secondary_label_qss())
        self.plot_title_label.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.MinimumExpanding,
        )

    def _configure_plot_text_edit(self) -> None:
        self.plot_text_edit.setReadOnly(True)
        self.plot_text_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.plot_text_edit.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        self.plot_text_edit.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.plot_text_edit.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )

    def _build_plot_content_layout(self) -> None:
        self.plot_content_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.plot_content_layout.addWidget(self.plot_title_label)
        self.plot_content_layout.addWidget(self.plot_text_edit)

        self.plot_section_layout.addLayout(self.plot_content_layout)

    def _calculate_plot_text_maximum_height(
        self,
        plot_text_edit: QPlainTextEdit,
        plot_text: str,
    ) -> int:
        if not plot_text:
            return PLOT_SECTION_MINIMUM_EMPTY_HEIGHT

        layout_document = QTextDocument()
        layout_document.setDefaultFont(plot_text_edit.font())
        layout_document.setDocumentMargin(plot_text_edit.document().documentMargin())
        layout_document.setPlainText(plot_text)
        text_width = plot_text_edit.viewport().width()
        if text_width <= 0:
            text_width = plot_text_edit.width() - 2 * plot_text_edit.frameWidth()
        layout_document.setTextWidth(max(1, text_width))

        content_margins = plot_text_edit.contentsMargins()
        measured_height = ceil(
            layout_document.size().height()
            + 2 * plot_text_edit.frameWidth()
            + content_margins.top()
            + content_margins.bottom()
        )
        return min(
            PLOT_SECTION_MAXIMUM_CONTENT_HEIGHT,
            max(PLOT_SECTION_MINIMUM_CONTENT_HEIGHT, measured_height),
        )

    def _update_plot_text_maximum_height(self) -> None:
        maximum_plot_text_height = self._calculate_plot_text_maximum_height(
            plot_text_edit=self.plot_text_edit,
            plot_text=self.plot_text_edit.toPlainText(),
        )
        if self.plot_text_edit.maximumHeight() != maximum_plot_text_height:
            self.plot_text_edit.setMaximumHeight(maximum_plot_text_height)
