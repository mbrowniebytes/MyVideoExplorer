from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QThread, Slot

from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_scan_handle import FileScanHandle
from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.file_util_worker_host_protocol import (
    FileUtilWorkerHost,
)


class FileUtilScanDispatcher(QObject):
    """Deliver scan callbacks on the thread that requested the scan."""

    def __init__(
        self,
        file_util: FileUtilWorkerHost,
        thread: QThread,
        handle: FileScanHandle,
        on_complete: Callable[[list[FileUtilModel]], None] | None,
        on_error: Callable[[FileScanFailure], None] | None,
        on_cancelled: Callable[[], None] | None,
    ) -> None:
        super().__init__()
        self.file_util = file_util
        self.scan_thread = thread
        self.handle = handle
        self.on_complete = on_complete
        self.on_error = on_error
        self.on_cancelled = on_cancelled
        self._items: list[FileUtilModel] | None = None
        self._error: FileScanFailure | None = None
        self._was_cancelled = False
        self._dispatched = False

    @Slot(object)
    def set_completed(self, items: list[FileUtilModel]) -> None:
        self._items = items

    @Slot(object)
    def set_failed(self, error: FileScanFailure) -> None:
        self._error = error

    @Slot()
    def set_cancelled(self) -> None:
        self._was_cancelled = True

    @Slot()
    def dispatch(self) -> None:
        if self._dispatched:
            return
        self._dispatched = True
        self.file_util._forget_task(self.scan_thread)
        if self.file_util._closed:
            self.deleteLater()
            return
        if self.handle.is_cancelled or self._was_cancelled:
            if self.on_cancelled is not None:
                self._call_callback(self.on_cancelled)
        elif self._error is not None:
            self._dispatch_error(self._error)
        elif self._items is not None:
            if self.on_complete is not None:
                self._call_callback(self.on_complete, self._items)
        else:
            error = FileScanFailure(
                [], [FileScanIssue("", "Worker ended without a result")]
            )
            self._dispatch_error(error)
        self.deleteLater()

    def _dispatch_error(self, error: FileScanFailure) -> None:
        if self.on_error is not None:
            self._call_callback(self.on_error, error)
        else:
            self.file_util.log_util.error(f"File scan failed: {error}")

    def _call_callback(self, callback: Callable, *args: object) -> None:
        try:
            callback(*args)
        except Exception as error:  # noqa: BLE001 - user callback must not kill scan
            self.file_util.log_util.error(f"File scan callback failed: {error}")
