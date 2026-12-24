from __future__ import annotations

from copy import deepcopy

from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.text.str_util import StrUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils
from MyVideoExplorer.widgets.labels.label_value_widget import LabelValueWidget

type MediaInfoField = tuple[str, object]
type MediaInfoFieldRow = list[MediaInfoField]
type MediaInfoFieldRows = list[MediaInfoFieldRow]


class MediaInfoCommonSection(QWidget, ThemableMixin):
    def __init__(
        self,
        str_util: StrUtil,
        lang: LangEn,
        log_util: LogUtil | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.log_util = log_util or LogUtil()
        self._ui_utils = UIUtils()
        self._current_view_mode: str | None = None
        self._current_nfo: dict | None = None
        self._field_widgets: list[LabelValueWidget] = []
        self.lang = lang
        self.setObjectName("section_common")
        self.setStyleSheet(APP_THEME.bottom_border_qss())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self.str_util = str_util

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        self.setStyleSheet(APP_THEME.bottom_border_qss())

    def build(self, nfo: dict, view_mode: str) -> None:
        nfo_snapshot = deepcopy(nfo)
        if self._current_nfo == nfo_snapshot and self._current_view_mode == view_mode:
            return
        nfo = nfo_snapshot
        media_info_strings = self.lang.ui.media_info

        if view_mode == "image_list":
            top_fields = [
                [
                    (media_info_strings.field_year, nfo.get("year", "")),
                    (media_info_strings.field_score, nfo.get("rating", "")),
                    (media_info_strings.field_rating, nfo.get("mpaa", "")),
                    (media_info_strings.field_runtime, nfo.get("runtime", "")),
                ],
                [(media_info_strings.field_tagline, nfo.get("tagline", ""))],
                [
                    (
                        media_info_strings.field_directors,
                        self.str_util.join_strings(nfo.get("directors", [])),
                    ),
                    (
                        media_info_strings.field_genres,
                        self.str_util.join_strings(nfo.get("genres", [])),
                    ),
                ],
            ]
        else:
            top_fields = [
                [(media_info_strings.field_title, nfo.get("title", ""))],
                [
                    (media_info_strings.field_year, nfo.get("year", "")),
                    (media_info_strings.field_score, nfo.get("rating", "")),
                    (media_info_strings.field_rating, nfo.get("mpaa", "")),
                    (media_info_strings.field_runtime, nfo.get("runtime", "")),
                ],
                [(media_info_strings.field_tagline, nfo.get("tagline", ""))],
                [
                    (
                        media_info_strings.field_directors,
                        self.str_util.join_strings(nfo.get("directors", [])),
                    ),
                    (
                        media_info_strings.field_genres,
                        self.str_util.join_strings(nfo.get("genres", [])),
                    ),
                ],
                [
                    (media_info_strings.field_set, nfo.get("set", "")),
                    (media_info_strings.field_source, nfo.get("source", "")),
                ],
            ]

        flat_fields = []
        for row in top_fields:
            for label, value in row:
                flat_fields.append((label, value))

        if len(self._field_widgets) == len(flat_fields):
            for widget, (label, value) in zip(self._field_widgets, flat_fields):
                widget.name = label
                widget.label_name.setText(label)
                widget.label_name.setVisible(bool(label))
                widget.set_value(value)
            self._current_nfo = nfo_snapshot
            self._current_view_mode = view_mode
            return

        self._ui_utils.clear_layout(self._layout)
        self._field_widgets = []

        col_layout = QVBoxLayout()
        col_layout.setContentsMargins(0, 0, 0, 0)
        for row in top_fields:
            row_layout = QHBoxLayout()
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(4)
            for label, value in row:
                lvw = LabelValueWidget(name=label, value=value, parent=self)
                self._field_widgets.append(lvw)
                row_layout.addWidget(lvw)
            col_layout.addLayout(row_layout)
        self._layout.addLayout(col_layout)

        self._current_nfo = nfo_snapshot
        self._current_view_mode = view_mode

    # Removed _clear_layout in favor of UIUtils.clear_layout
