from __future__ import annotations

import math

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QListWidget, QListWidgetItem

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel


class FileListView(QListWidget):
    """Horizontal list view displaying files in a folder with icons."""

    file_selected = Signal(object)

    def __init__(self, lang: LangEn) -> None:
        super().__init__()
        self.lang = lang
        self._signals_connected = False
        self.set_style()
        self._update_icon_size()

    def set_style(self) -> None:
        self.setViewMode(QListWidget.ViewMode.ListMode)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSpacing(8)

    def _update_icon_size(self) -> None:
        font_size = APP_THEME.font_size
        self.setMinimumHeight(math.ceil(font_size * 2.5))
        icon_size = math.ceil(font_size * 1.1)
        self.setIconSize(QSize(icon_size, icon_size))

    def connect_sigs(self) -> None:
        if self._signals_connected:
            return
        self.currentItemChanged.connect(self._emit_file_selected)
        self._signals_connected = True

    def _emit_file_selected(
        self,
        item: QListWidgetItem | None,
        _previous_item: QListWidgetItem | None = None,
    ) -> None:
        if item is None:
            return
        file_path = item.data(Qt.ItemDataRole.UserRole)
        if file_path:
            payload = SignalPayload(
                data=file_path,
                sender=self.__class__.__name__,
                name="File Selected",
                description="Emitted when a file is selected in FileListView.",
                flow=SignalFlow.USER_INPUT,
            )
            self.file_selected.emit(payload)

    def add_file_item(self, item: FileUtilModel) -> None:
        icon = self._get_icon(item.file_type)
        list_item = QListWidgetItem(icon, item.name)
        list_item.setData(Qt.ItemDataRole.UserRole, item.full_path)

        tooltip = self.lang.ui.file_list.tooltip_item.format(
            name=item.name,
            type=item.file_type or self.lang.ui.file_list.file_type_unknown,
            path=item.full_path,
        )
        list_item.setToolTip(tooltip)

        self.addItem(list_item)

    def _get_icon(self, file_type: str | None) -> QIcon:
        icon_name = "fa6s.file"

        if file_type == "video":
            icon_name = "fa6s.file-video"
        elif file_type in ("image", "poster"):
            icon_name = "fa6s.file-image"
        elif file_type == "nfo":
            icon_name = "fa6s.file-alt"
        else:
            icon_name = "fa6s.file"

        return APP_THEME.icon(icon_name, color=APP_THEME.text_color)

    def set_selected_file(self, file_path: str) -> None:
        signals_were_blocked = self.blockSignals(True)
        try:
            if not file_path:
                self.setCurrentRow(-1)
                return

            for row in range(self.count()):
                item = self.item(row)
                if item and item.data(Qt.ItemDataRole.UserRole) == file_path:
                    self.setCurrentRow(row)
                    self.scrollToItem(item)
                    return

            self.setCurrentRow(-1)
        finally:
            self.blockSignals(signals_were_blocked)

    def apply_theme(self) -> None:
        self.setStyleSheet(APP_THEME.list_qss())
        # File list rows render smaller than the app base font.
        self.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 4))
        self._update_icon_size()
