from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from MyVideoExplorer.app.app_signals_model import SignalFlow, SignalPayload
from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class FolderNav(QWidget, ThemableMixin):
    """Navigation sidebar coordinating folder selection and filter results.

    Root and genre changes are forwarded from `FolderFilters`, while filter
    results are published only for the latest request. Root refresh failures
    are logged and reported through `root_refresh_failed`. The
    `selected_folder_changed` and `enqueue_playlist_requested` signals remain
    declared for `AppContainer` connections, but no current action emits them.
    """

    root_folder_changed = Signal(object)
    selected_folder_changed = Signal(object)
    filtered_items_updated = Signal(object)
    genre_changed = Signal(object)
    enqueue_playlist_requested = Signal()
    root_refresh_failed = Signal(str)
    filter_failed = Signal(str)

    def __init__(self, folder_filter_widget: FolderFilters, log_util: LogUtil) -> None:
        super().__init__()
        self.log_util = log_util
        self._ui_utils = UIUtils()
        self.root_folders: list[str] = []
        self.folder_filter_widget = folder_filter_widget
        self._signals_connected = False
        self._filter_request_id = 0
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.timeout.connect(self.apply_filters)

    def build(self) -> FolderNav:
        """Builds the navigation UI and connects internal signals."""
        self.folder_filter_widget.build()

        layout = self._ui_utils.apply_compact_layout(self, QVBoxLayout)
        layout.setSpacing(10)
        layout.addWidget(self.folder_filter_widget)

        self._connect_sigs()
        return self

    def _handle_root_folder(self, payload: SignalPayload) -> None:
        self.root_folder_changed.emit(payload)
        self.log_util.debug(f"root_folder_changed emitted with: {payload.data}")

    def _handle_genre_changed(self, payload: SignalPayload) -> None:
        self.genre_changed.emit(payload)
        self.log_util.debug(f"genre_changed emitted with: {payload.data}")

    def _connect_sigs(self) -> None:
        if self._signals_connected:
            return
        self.folder_filter_widget.root_folder.connect(self._handle_root_folder)
        self.folder_filter_widget.filters_requested.connect(self.apply_filters)
        self.folder_filter_widget.scan_failed.connect(self._handle_filter_failed)
        self.folder_filter_widget.genre_changed.connect(self._handle_genre_changed)
        self._signals_connected = True

    def set_root_folders(self, paths: list[str]) -> None:
        """Sets the root folder for both buttons and filters."""

        self.log_util.debug(f"set_root_folders: paths:{paths}")
        self._filter_timer.stop()
        self._filter_request_id += 1
        self.root_folders = paths
        self.folder_filter_widget.root_folders = paths

        self._refresh_filters()

    def _refresh_filters(self) -> None:
        """Rebuild controls before scheduling the corresponding filter request."""
        try:
            self.folder_filter_widget.build_nav_combo()
        except RuntimeError as error:
            self._report_root_refresh_failure("build_nav_combo", error)
            return

        try:
            # Rebuild media combo to reflect current settings and roots
            self.folder_filter_widget.refresh_media_combo()
        except RuntimeError as error:
            self._report_root_refresh_failure("refresh_media_combo", error)
            return

        self._filter_timer.start(150)

    def _report_root_refresh_failure(self, operation: str, error: RuntimeError) -> None:
        message = f"{operation}: {error}"
        self.log_util.error(f"Folder navigation refresh failed: {message}")
        self.root_refresh_failed.emit(message)

    def _handle_filter_failed(self, message: str) -> None:
        self.log_util.error(f"Folder filtering scan failed: {message}")
        self.filter_failed.emit(message)

    def apply_filters(self) -> None:
        """Applies filters and emits results."""
        self._filter_timer.stop()
        self._filter_request_id += 1
        request_id = self._filter_request_id

        # Let FolderNavFilters choose a default root (first configured) when
        # no explicit folder is passed.
        self.folder_filter_widget.apply_filters(
            on_complete=lambda items: self._on_filters_applied(request_id, items)
        )

    def clear_saved_filter(self) -> None:
        request_id = self._filter_request_id
        self.folder_filter_widget.clear_saved_filter()
        if self._filter_request_id == request_id:
            self.apply_filters()

    def _on_filters_applied(
        self, request_id: int, filtered_items: list[FileUtilModel]
    ) -> None:
        if request_id != self._filter_request_id:
            return

        payload = SignalPayload(
            data=filtered_items,
            sender=self.__class__.__name__,
            name="Filtered Items Updated",
            description="Emitted when filtered items are updated.",
            flow=SignalFlow.USER_INPUT,
        )
        self.filtered_items_updated.emit(payload)
        self.log_util.debug(
            f"filtered_items_updated emitted with {len(filtered_items)} items"
        )

    def apply_theme(self) -> None:
        """Applies theme to itself and nested navigation components."""
        self.folder_filter_widget.apply_theme()
