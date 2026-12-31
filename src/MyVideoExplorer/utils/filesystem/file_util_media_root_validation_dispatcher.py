from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QThread, Slot

from MyVideoExplorer.utils.filesystem.file_util_worker_host_protocol import (
    FileUtilWorkerHost,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_result import (
    MediaRootValidationResult,
)


class FileUtilMediaRootValidationDispatcher(QObject):
    """Deliver root-validation callbacks on the thread that requested the task."""

    def __init__(
        self,
        file_util: FileUtilWorkerHost,
        thread: QThread,
        handle: MediaRootValidationHandle,
        on_complete: Callable[[MediaRootValidationResult], None] | None,
        on_error: Callable[[Exception], None] | None,
        on_cancelled: Callable[[], None] | None,
    ) -> None:
        super().__init__()
        self.file_util = file_util
        self.scan_thread = thread
        self.handle = handle
        self.on_complete = on_complete
        self.on_error = on_error
        self.on_cancelled = on_cancelled
        self._result: MediaRootValidationResult | None = None
        self._error: Exception | None = None
        self._was_cancelled = False
        self._dispatched = False

    @Slot(object)
    def set_completed(self, result: MediaRootValidationResult) -> None:
        self._result = result

    @Slot(object)
    def set_failed(self, error: Exception) -> None:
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
        elif self._result is not None:
            if self.on_complete is not None:
                self._call_callback(self.on_complete, self._result)
        else:
            self._dispatch_error(
                RuntimeError("Root validation worker ended without a result")
            )
        self.deleteLater()

    def _dispatch_error(self, error: Exception) -> None:
        if self.on_error is not None:
            self._call_callback(self.on_error, error)
        else:
            self.file_util.log_util.error(f"Media root validation failed: {error}")

    def _call_callback(self, callback: Callable, *args: object) -> None:
        try:
            callback(*args)
        except Exception as error:  # noqa: BLE001 - user callback must not kill task
            self.file_util.log_util.error(
                f"Media root validation callback failed: {error}"
            )
