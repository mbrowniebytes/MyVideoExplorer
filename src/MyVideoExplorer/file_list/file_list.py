from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from MyVideoExplorer.app.app_signals_model import SignalPayload
from MyVideoExplorer.file_list.file_list_view import FileListView
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.buttons.action_button import ActionButton


class FileList(QWidget, ThemableMixin):
    file_selected_intent = Signal(object)

    def __init__(self, file_util: FileUtil, log_util: LogUtil, lang: LangEn) -> None:
        super().__init__()
        self.log_util = log_util
        self.file_util = file_util
        self.lang = lang
        self._signals_connected = False
        self._container = QWidget(self)
        self.file_list_view = FileListView(self.lang)

        self.title_label = QLabel(self.lang.ui.file_list.title, parent=self)
        self.help_icon = QLabel("?", parent=self)

        tooltip = self.lang.ui.file_list.tooltip
        self.help_icon.setToolTip(tooltip)

        self.explorer_button = ActionButton(
            self, icon_name="fa6s.folder", tooltip=self.lang.ui.file_list.open_folder
        )
        self.explorer_button.clicked.connect(self._on_open_folder_clicked)
        self.explorer_button.setVisible(False)

    def build(self) -> QWidget:
        self._container = self._build_container()
        layout = QVBoxLayout(self._container)

        self.title_widget = self._build_title_widget()
        layout.addWidget(self.title_widget)
        layout.addWidget(self.file_list_view)

        self.apply_theme()

        self.connect_sigs()
        return self._container

    def _build_container(self) -> QWidget:
        container = QWidget(self)
        container.setObjectName("fileListContainer")
        container.setMaximumHeight(120)
        return container

    def _build_title_widget(self) -> QWidget:
        widget = QWidget(self)
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        layout.addWidget(self.title_label)
        layout.addWidget(self.help_icon)
        layout.addStretch()
        layout.addWidget(self.explorer_button)

        return widget

    def _on_open_folder_clicked(self) -> None:
        folder_path = self.file_list_view.property("current_folder")
        if folder_path and Path(folder_path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder_path))

    def _handle_file_selected_intent(self, payload: SignalPayload) -> None:
        self.file_selected_intent.emit(payload)
        self.log_util.debug(f"file_selected_intent emitted for: {payload.data}")

    def connect_sigs(self) -> None:
        if self._signals_connected:
            return
        self.file_list_view.file_selected.connect(self._handle_file_selected_intent)
        self.file_list_view.connect_sigs()
        self._signals_connected = True

    def refresh(self, folder_path: str, force: bool = False) -> None:
        """Reload folder contents when the path changes or data is invalidated."""
        current_folder = self.file_list_view.property("current_folder")
        if current_folder == folder_path and not force:
            return

        selected_path = None
        if current_folder == folder_path:
            current_item = self.file_list_view.currentItem()
            if current_item:
                selected_path = current_item.data(Qt.ItemDataRole.UserRole)

        self.update_file_list(folder_path)
        if selected_path:
            self.set_selected_file(selected_path)

    def set_selected_file(self, file_path: str) -> None:
        self.file_list_view.set_selected_file(file_path)

    def update_file_list(self, folder_path: str) -> None:
        self.file_list_view.setProperty("current_folder", folder_path)
        self.file_list_view.clear()

        if not folder_path:
            self.title_label.setText(self.lang.ui.file_list.title)
            self.help_icon.setToolTip(self.lang.ui.file_list.tooltip)
            self.explorer_button.setVisible(False)
            return

        listing = self.file_util.get_child_files_result(folder_path)
        items = listing.items
        for item in items:
            self.file_list_view.add_file_item(item)

        count = len(items)
        strings = self.lang.ui.file_list
        if listing.status == "partial":
            self.title_label.setText(
                strings.title_with_partial_count.format(count=count)
            )
            tooltip = (
                strings.tooltip_with_count.format(count=count)
                + "\n\n"
                + strings.error_partial
            )
        elif listing.status == "ok":
            self.title_label.setText(strings.title_with_count.format(count=count))
            tooltip = strings.tooltip_with_count.format(count=count)
        else:
            self.title_label.setText(strings.title_unavailable)
            error_message = {
                "missing": strings.error_missing,
                "not_directory": strings.error_not_directory,
                "unreadable": strings.error_unreadable,
            }.get(listing.status, strings.error_unreadable)
            tooltip = f"{strings.tooltip}\n\n{error_message}"

        self.help_icon.setToolTip(tooltip)

        self.explorer_button.setVisible(True)

        # Ensure the list widget logic is set up (theming/connections)
        if not self._signals_connected:
            self.connect_sigs()

    def apply_theme(self) -> None:
        self.file_list_view.apply_theme()

        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self._container.setStyleSheet(APP_THEME.container_qss())
        self._container.setFont(font)

        self.title_label.setStyleSheet(APP_THEME.label_qss("small"))

        self.help_icon.setStyleSheet(APP_THEME.help_icon_label_qss())
        self.help_icon.setFixedSize(16, 16)
        self.help_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.explorer_button.setStyleSheet(APP_THEME.small_button_qss())
