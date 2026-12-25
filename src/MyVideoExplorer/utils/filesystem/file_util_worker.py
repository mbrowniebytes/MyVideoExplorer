from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QThread, Signal, Slot

from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel

# required to prevent circular imports
if TYPE_CHECKING:
    from MyVideoExplorer.utils.filesystem.file_util import FileUtil


@dataclass(frozen=True)
class FileScanIssue:
    path: str
    message: str


@dataclass(frozen=True)
class MediaRootValidationIssue:
    path: str
    message: str


@dataclass(frozen=True)
class MediaRootValidationResult:
    valid_roots: tuple[str, ...]
    invalid_roots: tuple[str, ...]
    issues: tuple[MediaRootValidationIssue, ...]


class FileScanFailure(Exception):
    def __init__(self, partial_items: list[FileUtilModel], issues: list[FileScanIssue]):
        self.partial_items = partial_items
        self.issues = issues
        summary = "; ".join(f"{issue.path}: {issue.message}" for issue in issues)
        super().__init__(summary or "File scan failed")


class FileUtilTaskHandle:
    """Cooperative cancellation token for a background filesystem task."""

    def __init__(self) -> None:
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()


class FileScanHandle(FileUtilTaskHandle):
    """Cooperative cancellation token for a background file scan."""


class MediaRootValidationHandle(FileUtilTaskHandle):
    """Cooperative cancellation token for background media-root validation."""


class FileUtilWorker(QObject):
    completed = Signal(object)
    failed = Signal(object)
    cancelled = Signal()
    finished = Signal()

    def __init__(
        self,
        file_util: FileUtil,
        path: str,
        depth: int,
        handle: FileScanHandle,
    ) -> None:
        super().__init__()
        self.file_util = file_util
        self.path = path
        self.depth = depth
        self.handle = handle

    @Slot()
    def run(self) -> None:
        items: list[FileUtilModel] = []
        issues: list[FileScanIssue] = []
        try:
            items = self.file_util._get_files_from_path(
                self.path,
                self.depth,
                issues=issues,
                cancel_event=self.handle._cancel_event,
            )
            if self.handle.is_cancelled:
                self.cancelled.emit()
            elif issues:
                self.failed.emit(FileScanFailure(items, issues))
            else:
                self.completed.emit(items)
        except Exception as error:  # noqa: BLE001 - worker boundary, emits to UI
            issues.append(FileScanIssue(self.path, str(error)))
            self.failed.emit(FileScanFailure(items, issues))
        finally:
            self.finished.emit()


class FileUtilMediaRootValidationWorker(QObject):
    completed = Signal(object)
    failed = Signal(object)
    cancelled = Signal()
    finished = Signal()

    def __init__(
        self,
        file_util: FileUtil,
        paths: Sequence[str],
        handle: MediaRootValidationHandle,
    ) -> None:
        super().__init__()
        self.file_util = file_util
        self.paths = paths
        self.handle = handle

    @Slot()
    def run(self) -> None:
        try:
            result = self.file_util._validate_media_roots(self.paths, self.handle)
            if self.handle.is_cancelled:
                self.cancelled.emit()
            else:
                self.completed.emit(result)
        except Exception as error:  # noqa: BLE001 - worker boundary, emits to UI
            self.failed.emit(error)
        finally:
            self.finished.emit()


class FileUtilScanDispatcher(QObject):
    """Deliver scan callbacks on the thread that requested the scan."""

    def __init__(
        self,
        file_util: FileUtil,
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


class FileUtilMediaRootValidationDispatcher(QObject):
    """Deliver root-validation callbacks on the thread that requested the task."""

    def __init__(
        self,
        file_util: FileUtil,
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
