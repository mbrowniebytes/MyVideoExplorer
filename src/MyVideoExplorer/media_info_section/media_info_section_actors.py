from __future__ import annotations

import pathlib
from copy import deepcopy

from PySide6.QtWidgets import QHeaderView, QSizePolicy, QVBoxLayout, QWidget

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.labels.label_value_widget import LabelValueWidget
from MyVideoExplorer.widgets.simple_table.simple_table_widget import SimpleTableWidget

ACTOR_TABLE_COLUMN_KEYS = ["order", "name", "role", "thumb"]
ACTOR_TABLE_COLUMN_RESIZE_MODES = [
    QHeaderView.ResizeMode.ResizeToContents,
    QHeaderView.ResizeMode.Stretch,
    QHeaderView.ResizeMode.Stretch,
    QHeaderView.ResizeMode.ResizeToContents,
]


class MediaInfoActorsSection(ThemableMixin, QWidget):
    def __init__(
        self,
        lang: LangEn,
        log_util: LogUtil | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.log_util = log_util
        self.lang = lang

        self._current_actor_items: list[dict] | None = None
        self.actors_title_widget: LabelValueWidget | None = None
        self.actors_table_widget: SimpleTableWidget | None = None

        self.actors_section_layout = QVBoxLayout(self)

        self._configure_section_frame()
        self._configure_section_layout()

    def build(self, actor_items: list[dict]) -> None:
        actor_snapshot = deepcopy(actor_items)
        if self._current_actor_items == actor_snapshot:
            return

        actor_table_rows = self._build_actor_table_rows(actor_snapshot)

        if self.actors_table_widget is None:
            self._build_actors_table_section(actor_table_rows)
        else:
            self.actors_table_widget.update_rows(rows=actor_table_rows)
            self.apply_theme()

        self._current_actor_items = actor_snapshot

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        self.setStyleSheet(APP_THEME.bottom_border_qss())
        if self.actors_table_widget is not None:
            self.actors_table_widget.apply_theme()

    def _configure_section_frame(self) -> None:
        self.setObjectName("section_actors")
        self.setStyleSheet(APP_THEME.bottom_border_qss())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def _configure_section_layout(self) -> None:
        self.actors_section_layout.setContentsMargins(0, 0, 0, 0)
        self.actors_section_layout.setSpacing(0)

    def _build_actors_table_section(self, actor_table_rows: list[dict]) -> None:
        media_info_strings = self.lang.ui.media_info
        self.actors_title_widget = LabelValueWidget(
            media_info_strings.section_actors, parent=self
        )
        self.actors_table_widget = SimpleTableWidget(
            rows=actor_table_rows,
            cols=ACTOR_TABLE_COLUMN_KEYS,
            headers=[
                media_info_strings.column_order,
                media_info_strings.column_name,
                media_info_strings.column_role,
                media_info_strings.column_thumb,
            ],
            resize_modes=ACTOR_TABLE_COLUMN_RESIZE_MODES,
        )

        self.actors_section_layout.addWidget(self.actors_title_widget)
        self.actors_section_layout.addWidget(self.actors_table_widget)

    def _build_actor_table_rows(self, actor_items: list[dict]) -> list[dict]:
        actor_table_rows: list[dict] = []

        for actor_item in actor_items:
            actor_table_row = dict(actor_item)
            actor_table_row["thumb"] = pathlib.Path(
                actor_table_row.get("thumb", "")
            ).suffix
            actor_table_rows.append(actor_table_row)

        return actor_table_rows
