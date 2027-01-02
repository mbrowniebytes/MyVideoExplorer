from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtGui import QBrush, QCloseEvent, QColor
from PySide6.QtWidgets import QListWidget, QListWidgetItem

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.folder_list.folder_accessibility_check import (
    FolderAccessibilityCheck,
)
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.logging.log_util import LogUtil


class FolderListView(QListWidget):
    ACCESSIBILITY_SHUTDOWN_TIMEOUT_MS = 2000

    folder_selected = Signal(object)

    def __init__(self, log_util: LogUtil, lang: LangEn) -> None:
        super().__init__()
        self.lang = lang
        self._signals_connected = False
        self._accessibility_generation = 0
        self._accessibility_workers: dict[int, FolderAccessibilityCheck] = {}
        self._pending_accessibility_request: tuple[int, list[str]] | None = None
        self._accessibility_thread_pool = QThreadPool(self)
        self._closed = False
        self.connect_sigs()

    def connect_sigs(self) -> None:
        if self._signals_connected:
            return
        self.itemClicked.connect(self._on_item_clicked)
        self._signals_connected = True

    def apply_theme(self) -> None:
        APP_THEME.setup_list_widget(self)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        folder_path = item.data(Qt.ItemDataRole.UserRole)
        if folder_path:
            # Emit first to let controller update
            payload = SignalPayload(
                data=folder_path,
                sender=self.__class__.__name__,
                name="Folder Selected",
                description="Emitted when a folder is selected in FolderListView.",
                flow=SignalFlow.USER_INPUT,
            )
            self.folder_selected.emit(payload)

    def clear_items(self) -> None:
        """
        Remove all items through Python instead of ``QListWidget.clear()``.

        ``clear()`` deletes the items inside Qt, which under PySide 6.11 can
        leave stale item wrappers behind and crashed the app with an access
        violation when the list was rebuilt repeatedly (e.g. on filter save).
        ``takeItem`` hands each item back to Python so shiboken deletes it and
        invalidates its wrapper in one step.
        """
        self.setCurrentRow(-1)
        while self.count():
            item = self.takeItem(self.count() - 1)
            del item

    def show_loading_state(self, folders: list[str] | None = None) -> None:
        self._accessibility_generation += 1
        self._cancel_accessibility_checks()
        self.setUpdatesEnabled(False)
        try:
            text = self.lang.ui.folder_list.loading
            if folders:
                text += f"\n\n{',\n'.join(folders)}"
            loading_item = QListWidgetItem(f"\n\n\n {text}")
            loading_item.setFlags(Qt.ItemFlag.NoItemFlags)
            loading_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.clear_items()
            self.addItem(loading_item)
        finally:
            self.setUpdatesEnabled(True)

    def show_empty_state(self, root_path: str = "", message: str = "") -> None:
        """Show a friendly empty state in the folder list.
        Args:
            root_path: optional path that produced no results (displayed when provided)
            message: optional custom message to display instead of the default text
        """
        self._accessibility_generation += 1
        self._cancel_accessibility_checks()
        self.setUpdatesEnabled(False)
        try:
            strings = self.lang.ui.folder_list
            self.clear_items()
            if message:
                text = message
            elif root_path:
                root_label = FileUtils.normalize_path(root_path)
                text = strings.empty_state_under_root.format(root=root_label)
            else:
                text = strings.empty_state

            empty_item = QListWidgetItem(text)
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            empty_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.addItem(empty_item)
        finally:
            self.setUpdatesEnabled(True)

    def add_folder_item(
        self,
        item: FileUtilModel,
        icon_name: str = "fa6s.folder",
        *,
        check_accessibility: bool = True,
    ) -> None:
        icon_name = item.icon_name or icon_name
        prefix = "  " * item.depth
        if item.depth > 0:
            prefix += APP_THEME.indent_indicator * item.depth
        prefix += " "

        icon = APP_THEME.icon(icon_name, color=APP_THEME.text_color)
        list_item = QListWidgetItem(icon, f"{prefix}{item.name}")
        list_item.setData(Qt.ItemDataRole.UserRole, item.full_path)
        list_item.setData(Qt.ItemDataRole.UserRole + 1, icon_name)
        list_item.setData(Qt.ItemDataRole.UserRole + 2, item.icon_name)
        if check_accessibility:
            self._set_accessibility_style(
                list_item, FileUtils.is_dir_accessible(item.full_path)
            )
        self.addItem(list_item)

    def _set_accessibility_style(
        self, item: QListWidgetItem, is_accessible: bool
    ) -> None:
        if is_accessible:
            item.setForeground(QBrush())
            item.setToolTip("")
        else:
            item.setForeground(QColor("gray"))
            item.setToolTip(self.lang.ui.folder_list.inaccessible_tooltip)

    def _check_accessibility_async(
        self, generation: int, folder_items: list[FileUtilModel]
    ) -> None:
        if self._closed:
            return
        paths = list(dict.fromkeys(item.full_path for item in folder_items))
        if self._accessibility_workers:
            self._pending_accessibility_request = (generation, paths)
            for worker in self._accessibility_workers.values():
                worker.cancel()
            return
        self._start_accessibility_check(generation, paths)

    def _cancel_accessibility_checks(self) -> None:
        self._pending_accessibility_request = None
        for worker in self._accessibility_workers.values():
            worker.cancel()

    def _start_accessibility_check(self, generation: int, paths: list[str]) -> None:
        if self._closed:
            return
        worker = FolderAccessibilityCheck(
            generation,
            paths,
        )
        worker.signals.completed.connect(self._apply_accessibility_results)
        self._accessibility_workers[generation] = worker
        self._accessibility_thread_pool.start(worker)

    def _apply_accessibility_results(
        self, generation: int, results: dict[str, bool]
    ) -> None:
        self._accessibility_workers.pop(generation, None)
        if self._closed:
            return
        if generation == self._accessibility_generation:
            for row in range(self.count()):
                item = self.item(row)
                if item is None:
                    continue
                path = item.data(Qt.ItemDataRole.UserRole)
                if path in results:
                    self._set_accessibility_style(item, results[path])
        pending = self._pending_accessibility_request
        self._pending_accessibility_request = None
        if pending is not None and pending[0] == self._accessibility_generation:
            self._start_accessibility_check(*pending)

    def shutdown_accessibility_checks(self, timeout_ms: int | None = None) -> bool:
        """Cancel and bounded-wait for this view's accessibility checks."""
        self._closed = True
        self._accessibility_generation += 1
        self._cancel_accessibility_checks()
        timeout = (
            self.ACCESSIBILITY_SHUTDOWN_TIMEOUT_MS
            if timeout_ms is None
            else max(0, timeout_ms)
        )
        completed = self._accessibility_thread_pool.waitForDone(timeout)
        if completed:
            self._accessibility_workers.clear()
        return completed

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.shutdown_accessibility_checks():
            event.accept()
        else:
            event.ignore()

    def refresh_icons(self, get_icon_func) -> None:
        for row in range(self.count()):
            item = self.item(row)
            path = item.data(Qt.ItemDataRole.UserRole)
            if not path:
                continue

            new_icon_name = item.data(Qt.ItemDataRole.UserRole + 2) or get_icon_func(
                path
            )
            old_icon_name = item.data(Qt.ItemDataRole.UserRole + 1)

            if new_icon_name != old_icon_name:
                icon = APP_THEME.icon(new_icon_name, color=APP_THEME.text_color)
                item.setIcon(icon)
                item.setData(Qt.ItemDataRole.UserRole + 1, new_icon_name)

    def set_selected_folder(self, folder_path: str) -> None:
        if not folder_path:
            if self.currentRow() != -1:
                self.setCurrentRow(-1)
            return

        target_identity = FileUtils.path_identity(folder_path)
        for row in range(self.count()):
            item = self.item(row)
            if (
                item
                and FileUtils.path_identity(item.data(Qt.ItemDataRole.UserRole) or "")
                == target_identity
            ):
                if self.currentRow() != row:
                    self.setCurrentRow(row)
                    self.scrollToItem(item)
                return

        if self.currentRow() != -1:
            self.setCurrentRow(-1)

    def populate_view(
        self,
        items: list[FileUtilModel],
        get_icon_func=None,
        on_complete: Callable[[list[FileUtilModel]], None] | None = None,
        sort_option: str = "default",
        sort_order: str = "asc",
    ) -> None:
        """Sorts and populates the FolderListView."""
        self._accessibility_generation += 1
        self._cancel_accessibility_checks()
        self.setUpdatesEnabled(False)
        try:
            folder_items = [item for item in items if item.is_dir]
            if sort_option in {
                "filter_sort",
                "last_played",
                "qty_played",
            } and any(item.sort_index is not None for item in folder_items):
                folder_items.sort(
                    key=lambda item: (
                        item.sort_index
                        if item.sort_index is not None
                        else float("inf"),
                        item.depth,
                        FileUtils.path_identity(item.full_path),
                    )
                )
            else:
                folder_items.sort(
                    key=lambda item: (
                        FileUtils.normalize_path(item.full_path).casefold(),
                        FileUtils.normalize_path(item.full_path),
                    ),
                )

            if sort_order == "desc":
                folder_items.reverse()

            self.clear_items()
            if not folder_items:
                self.show_empty_state()
            else:
                for item in folder_items:
                    icon_name = (
                        get_icon_func(item.full_path)
                        if get_icon_func
                        else "fa6s.folder"
                    )
                    self.add_folder_item(item, icon_name, check_accessibility=False)
                generation = self._accessibility_generation
                self._check_accessibility_async(generation, folder_items)

            if on_complete:
                on_complete(folder_items)
        finally:
            self.setUpdatesEnabled(True)

    def folder_paths(self) -> list[str]:
        """Return the folder paths in their current visible order."""
        return [
            path
            for row in range(self.count())
            if (item := self.item(row)) is not None
            and (path := item.data(Qt.ItemDataRole.UserRole))
        ]

    def select_next_folder(self, step: int = 1) -> None:
        folder_rows = [
            row
            for row in range(self.count())
            if (item := self.item(row)) is not None
            and item.data(Qt.ItemDataRole.UserRole)
        ]
        if not folder_rows:
            return

        current_row = self.currentRow()
        if current_row not in folder_rows:
            new_row = folder_rows[0] if step >= 0 else folder_rows[-1]
        else:
            current_index = folder_rows.index(current_row)
            new_index = max(0, min(len(folder_rows) - 1, current_index + step))
            new_row = folder_rows[new_index]
        item = self.item(new_row)
        if item is None:
            return

        folder_path = item.data(Qt.ItemDataRole.UserRole)
        if not folder_path:
            return

        if self.currentRow() == new_row:
            return

        self.setCurrentRow(new_row)
        self.scrollToItem(item)
        payload = SignalPayload(
            data=folder_path,
            sender=self.__class__.__name__,
            name="Folder Selected",
            description="Emitted when a folder is selected in FolderListView.",
            flow=SignalFlow.USER_INPUT,
        )
        self.folder_selected.emit(payload)

    def has_folders(self) -> bool:
        """Returns True if the list contains at least one real folder item."""
        for row in range(self.count()):
            item = self.item(row)
            if item and item.data(Qt.ItemDataRole.UserRole):
                return True
        return False
