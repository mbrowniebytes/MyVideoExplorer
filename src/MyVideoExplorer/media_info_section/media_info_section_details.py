from __future__ import annotations

from copy import deepcopy

from PySide6.QtWidgets import QHeaderView, QSizePolicy, QVBoxLayout, QWidget

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info_id_link_formatter import (
    MediaInfoIdLinkFormatter,
)
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils
from MyVideoExplorer.widgets.labels.label_value_widget import LabelValueWidget
from MyVideoExplorer.widgets.simple_table.simple_table_widget import SimpleTableWidget


class MediaInfoDetailsSection(QWidget, ThemableMixin):
    VIDEO_TABLE_COLUMN_KEYS = [
        "resolution",
        "codec",
        "bitrate",
        "runtime",
        "language",
        "aspect",
        "width",
        "height",
        "format",
    ]
    VIDEO_TABLE_COLUMN_RESIZE_MODES = [
        QHeaderView.ResizeMode.ResizeToContents,
    ] * len(VIDEO_TABLE_COLUMN_KEYS)

    AUDIO_TABLE_COLUMN_KEYS = ["channels", "codec", "bitrate", "language"]
    AUDIO_TABLE_COLUMN_RESIZE_MODES = [
        QHeaderView.ResizeMode.ResizeToContents,
        QHeaderView.ResizeMode.ResizeToContents,
        QHeaderView.ResizeMode.ResizeToContents,
        QHeaderView.ResizeMode.Stretch,
    ]

    SUBTITLE_TABLE_COLUMN_KEYS = ["language"]
    SUBTITLE_TABLE_COLUMN_RESIZE_MODES = [QHeaderView.ResizeMode.Stretch]

    def __init__(
        self,
        lang: LangEn,
        log_util: LogUtil | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.log_util = log_util or LogUtil()
        self.lang = lang
        self._ui_utils = UIUtils()

        self._current_identifier_items: list[dict] | None = None
        self._current_video_items: list[dict] | None = None
        self._current_audio_items: list[dict] | None = None
        self._current_subtitle_items: list[dict] | None = None
        self._id_link_formatter = MediaInfoIdLinkFormatter()

        self.details_section_layout = QVBoxLayout(self)

        self._configure_section_frame()
        self._configure_section_layout()

    def _configure_section_frame(self) -> None:
        self.setStyleSheet(APP_THEME.bottom_border_qss())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def _configure_section_layout(self) -> None:
        self.details_section_layout.setContentsMargins(0, 0, 0, 0)
        self.details_section_layout.setSpacing(0)

    def _clear_details_section_layout(self) -> None:
        self._ui_utils.clear_layout(self.details_section_layout)

    def build_ids(self, identifier_items: list[dict]) -> None:
        self.setObjectName("section_ids")
        identifier_snapshot = deepcopy(identifier_items)

        if self._current_identifier_items == identifier_snapshot:
            return

        identifiers_html = ", ".join(
            self._id_link_formatter.build_id_detail_html_values(identifier_snapshot)
        )

        existing_identifier_widget = self._find_existing_label_value_widget()

        if existing_identifier_widget is not None:
            existing_identifier_widget.set_value(identifiers_html)
        else:
            self._clear_details_section_layout()
            self.details_section_layout.addWidget(
                LabelValueWidget(
                    self.lang.ui.media_info.ids_label,
                    identifiers_html,
                    is_link=True,
                    parent=self,
                )
            )

        self._current_identifier_items = identifier_snapshot

    def build_videos(self, video_items: list[dict]) -> None:
        self.setObjectName("section_videos")
        video_snapshot = deepcopy(video_items)

        if self._current_video_items == video_snapshot:
            return

        self._build_or_update_table_section(
            section_title=self.lang.ui.media_info.section_videos,
            table_rows=video_snapshot,
            table_column_keys=self.VIDEO_TABLE_COLUMN_KEYS,
            table_column_headers=[
                self.lang.ui.media_info.column_resolution,
                self.lang.ui.media_info.column_codec,
                self.lang.ui.media_info.column_bitrate,
                self.lang.ui.media_info.column_runtime,
                self.lang.ui.media_info.column_language,
                self.lang.ui.media_info.column_aspect,
                self.lang.ui.media_info.column_width,
                self.lang.ui.media_info.column_height,
                self.lang.ui.media_info.column_format,
            ],
            table_column_resize_modes=self.VIDEO_TABLE_COLUMN_RESIZE_MODES,
        )
        self._current_video_items = video_snapshot

    def build_audios(self, audio_items: list[dict]) -> None:
        self.setObjectName("section_audios")
        audio_snapshot = deepcopy(audio_items)

        if self._current_audio_items == audio_snapshot:
            return

        self._build_or_update_table_section(
            section_title=self.lang.ui.media_info.section_audios,
            table_rows=audio_snapshot,
            table_column_keys=self.AUDIO_TABLE_COLUMN_KEYS,
            table_column_headers=[
                self.lang.ui.media_info.column_channels,
                self.lang.ui.media_info.column_codec,
                self.lang.ui.media_info.column_bitrate,
                self.lang.ui.media_info.column_language,
            ],
            table_column_resize_modes=self.AUDIO_TABLE_COLUMN_RESIZE_MODES,
        )
        self._current_audio_items = audio_snapshot

    def build_subtitles(self, subtitle_items: list[dict]) -> None:
        self.setObjectName("section_subtitles")
        subtitle_snapshot = deepcopy(subtitle_items)

        if self._current_subtitle_items == subtitle_snapshot:
            return

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build_or_update_table_section(
            section_title=self.lang.ui.media_info.section_subtitles,
            table_rows=subtitle_snapshot,
            table_column_keys=self.SUBTITLE_TABLE_COLUMN_KEYS,
            table_column_headers=[self.lang.ui.media_info.column_language],
            table_column_resize_modes=self.SUBTITLE_TABLE_COLUMN_RESIZE_MODES,
        )
        self._current_subtitle_items = subtitle_snapshot

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        self.setStyleSheet(APP_THEME.bottom_border_qss())
        table_widget = self._find_existing_table_widget()
        if table_widget is not None:
            table_widget.apply_theme()

    def _build_or_update_table_section(
        self,
        section_title: str,
        table_rows: list[dict],
        table_column_keys: list[str],
        table_column_headers: list[str],
        table_column_resize_modes: list[QHeaderView.ResizeMode],
    ) -> None:
        existing_table_widget = self._find_existing_table_widget()

        if existing_table_widget is not None:
            existing_table_widget.update_rows(rows=table_rows)
            return

        self._clear_details_section_layout()
        self.details_section_layout.addWidget(
            LabelValueWidget(section_title, parent=self)
        )
        table = SimpleTableWidget(
            rows=table_rows,
            cols=table_column_keys,
            headers=table_column_headers,
            resize_modes=table_column_resize_modes,
            parent=self,
        )
        self.details_section_layout.addWidget(table)

    def _find_existing_label_value_widget(self) -> LabelValueWidget | None:
        for layout_index in range(self.details_section_layout.count()):
            item = self.details_section_layout.itemAt(layout_index)
            layout_widget = item.widget() if item else None

            if isinstance(layout_widget, LabelValueWidget):
                return layout_widget

        return None

    def _find_existing_table_widget(self) -> SimpleTableWidget | None:
        for layout_index in range(self.details_section_layout.count()):
            item = self.details_section_layout.itemAt(layout_index)
            layout_widget = item.widget() if item else None

            if isinstance(layout_widget, SimpleTableWidget):
                return layout_widget

        return None
