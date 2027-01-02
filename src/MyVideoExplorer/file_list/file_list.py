from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.file_list.file_list_view import FileListView
from MyVideoExplorer.file_list.file_list_worker import FileListWorker
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_directory_listing import (
    DirectoryListingStatus,
)
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.buttons.action_button import ActionButton


class FileList(QWidget, ThemableMixin):
    WORKER_SHUTDOWN_TIMEOUT_MS = 2000
    ROW_BATCH_SIZE = 100

    file_selected_intent = Signal(object)

    def __init__(self, file_util: FileUtil, log_util: LogUtil, lang: LangEn) -> None:
        super().__init__()
        self.log_util = log_util
        self.file_util = file_util
        self.lang = lang
        self._signals_connected = False
        self._generation = 0
        self._worker: FileListWorker | None = None
        self._workers: set[FileListWorker] = set()
        self._pending_selection_path: str | None = None
        self._population_generation: int | None = None
        self._population_items: tuple[FileUtilModel, ...] = ()
        self._population_index = 0
        self._population_selected_path: str | None = None
        self._closed = False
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
        if self._closed:
            return
        current_folder = self.file_list_view.property("current_folder")
        if current_folder == folder_path and not force:
            return

        selected_path = None
        if current_folder == folder_path:
            current_item = self.file_list_view.currentItem()
            if current_item:
                selected_path = current_item.data(Qt.ItemDataRole.UserRole)

        self._generation += 1
        self._pending_selection_path = selected_path
        self._population_generation = None
        self._population_items = ()
        self._population_index = 0
        self._population_selected_path = None
        for worker in tuple(self._workers):
            worker.cancel()

        self.file_list_view.setProperty("current_folder", folder_path)
        self.file_list_view.clear()
        if not folder_path:
            self._apply_empty_folder()
            return

        strings = self.lang.ui.file_list
        self.title_label.setText(strings.title)
        self.help_icon.setToolTip(strings.tooltip)
        self.explorer_button.setVisible(True)

        worker = FileListWorker(
            self.file_util, folder_path, self._generation, parent=self
        )
        self._worker = worker
        self._workers.add(worker)
        worker.listing_ready.connect(self._on_listing_ready)
        worker.failed.connect(self._on_listing_failed)
        worker.finished.connect(lambda worker=worker: self._on_worker_finished(worker))
        worker.start()

    def set_selected_file(self, file_path: str) -> None:
        if self._population_generation is not None:
            self._population_selected_path = file_path or None
        elif self._worker is not None:
            self._pending_selection_path = file_path or None
        self.file_list_view.set_selected_file(file_path)

    def _apply_listing(
        self,
        folder_path: str,
        items: Sequence[FileUtilModel],
        status: DirectoryListingStatus,
    ) -> None:
        self._prepare_listing(folder_path, len(items), status)
        for item in items:
            self.file_list_view.add_file_item(item)

    def _prepare_listing(
        self, folder_path: str, count: int, status: DirectoryListingStatus
    ) -> None:
        self.file_list_view.setProperty("current_folder", folder_path)
        self.file_list_view.clear()

        if not folder_path:
            self._apply_empty_folder()
            return

        strings = self.lang.ui.file_list
        if status == "partial":
            self.title_label.setText(
                strings.title_with_partial_count.format(count=count)
            )
            tooltip = (
                strings.tooltip_with_count.format(count=count)
                + "\n\n"
                + strings.error_partial
            )
        elif status == "ok":
            self.title_label.setText(strings.title_with_count.format(count=count))
            tooltip = strings.tooltip_with_count.format(count=count)
        else:
            self.title_label.setText(strings.title_unavailable)
            error_message = {
                "missing": strings.error_missing,
                "not_directory": strings.error_not_directory,
                "unreadable": strings.error_unreadable,
            }.get(status, strings.error_unreadable)
            tooltip = f"{strings.tooltip}\n\n{error_message}"

        self.help_icon.setToolTip(tooltip)

        self.explorer_button.setVisible(True)

        # Ensure the list widget logic is set up (theming/connections)
        if not self._signals_connected:
            self.connect_sigs()

    def _apply_empty_folder(self) -> None:
        strings = self.lang.ui.file_list
        self.title_label.setText(strings.title)
        self.help_icon.setToolTip(strings.tooltip)
        self.explorer_button.setVisible(False)

    def _on_listing_ready(
        self,
        generation: int,
        folder_path: str,
        result: tuple[tuple[FileUtilModel, ...], DirectoryListingStatus],
    ) -> None:
        if generation != self._generation or self._closed:
            return
        items, status = result
        self._prepare_listing(folder_path, len(items), status)
        selected_path = self._pending_selection_path
        self._pending_selection_path = None
        self._population_generation = generation
        self._population_items = items
        self._population_index = 0
        self._population_selected_path = selected_path
        QTimer.singleShot(0, self._populate_listing_batch)

    def _populate_listing_batch(self) -> None:
        generation = self._population_generation
        if generation is None or generation != self._generation or self._closed:
            return

        batch_end = min(
            self._population_index + self.ROW_BATCH_SIZE,
            len(self._population_items),
        )
        for item in self._population_items[self._population_index : batch_end]:
            self.file_list_view.add_file_item(item)
        self._population_index = batch_end

        if batch_end < len(self._population_items):
            QTimer.singleShot(0, self._populate_listing_batch)
            return

        selected_path = self._population_selected_path
        self._population_generation = None
        self._population_items = ()
        self._population_index = 0
        self._population_selected_path = None
        if selected_path:
            self.file_list_view.set_selected_file(selected_path)

    def _on_listing_failed(self, generation: int, folder_path: str, error: str) -> None:
        if generation != self._generation or self._closed:
            return
        self.log_util.error(f"Failed to list files in {folder_path}: {error}")
        self._apply_listing(folder_path, (), "unreadable")
        self._pending_selection_path = None

    def _on_worker_finished(self, worker: FileListWorker) -> None:
        self._workers.discard(worker)
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()

    def shutdown(self) -> bool:
        """Cancel and bounded-wait for this widget's outstanding listing workers."""
        self._closed = True
        self._generation += 1
        self._population_generation = None
        self._population_items = ()
        self._population_selected_path = None
        deadline = time.monotonic() + self.WORKER_SHUTDOWN_TIMEOUT_MS / 1000
        workers = tuple(self._workers)
        for worker in workers:
            worker.cancel()

        overdue = False
        for worker in workers:
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            try:
                overdue = not worker.wait(remaining_ms) or overdue
            except RuntimeError:
                continue
        return not overdue

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.shutdown():
            event.accept()
        else:
            event.ignore()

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
