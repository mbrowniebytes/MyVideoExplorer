from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from time import sleep
from typing import Any

from PySide6.QtCore import Qt, QThread

from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_scan_handle import FileScanHandle
from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.file_util_scan_dispatcher import (
    FileUtilScanDispatcher,
)
from MyVideoExplorer.utils.filesystem.file_util_scan_worker import FileUtilScanWorker
from MyVideoExplorer.utils.filesystem.file_util_worker_host_protocol import (
    FileUtilWorkerHost,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)

FILESYSTEM_TASK_SHUTDOWN_TIMEOUT_MS = 2000


class FileUtilAsyncScanManager:
    """Own asynchronous filesystem scan tasks and their lifecycle."""

    def __init__(self, file_util: FileUtilWorkerHost) -> None:
        self.file_util = file_util
        self._scan_lock = threading.Lock()
        self.active_tasks: list[dict[str, Any]] = []
        self.closed = False

    def get_files_from_path_async(
        self,
        path: str,
        depth: int = 0,
        on_complete: Callable[[list[FileUtilModel]], None] | None = None,
        *,
        on_error: Callable[[FileScanFailure], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
    ) -> FileScanHandle:
        if self.closed:
            raise RuntimeError("FileUtil is closed")
        thread = QThread()
        handle = FileScanHandle()
        worker = FileUtilScanWorker(self.file_util, path, depth, handle)
        dispatcher = FileUtilScanDispatcher(
            self.file_util,
            thread,
            handle,
            on_complete,
            on_error,
            on_cancelled,
        )
        self.spawn_async_task(thread, worker, dispatcher, handle)
        return handle

    def get_files_from_path(
        self,
        path: str,
        depth: int = 0,
        callback: Callable[[list[FileUtilModel]], None] | None = None,
        *,
        issues: list[FileScanIssue] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[FileUtilModel]:
        """Collect directory and file metadata for an asynchronous scan."""
        if issues is None:
            issues = []
        if cancel_event is not None and cancel_event.is_set():
            return []

        target = Path(path)
        try:
            entries = self.file_util._scan_directory(target)
        except Exception as error:  # noqa: BLE001 - scan must survive bad directory
            issues.append(FileScanIssue(str(target), str(error)))
            if callback:
                callback([])
            return []

        items: list[FileUtilModel] = []
        for entry in entries:
            if cancel_event is not None and cancel_event.is_set():
                break
            try:
                if self.file_util.scan_delay_seconds:
                    sleep(self.file_util.scan_delay_seconds)
                if entry.is_dir(follow_symlinks=False):
                    items.append(
                        self.file_util.build_folder_item(entry.path, depth=depth)
                    )
                    items.extend(
                        self.get_files_from_path(
                            entry.path,
                            depth + 1,
                            callback,
                            issues=issues,
                            cancel_event=cancel_event,
                        )
                    )
                elif entry.is_file(follow_symlinks=False):
                    items.append(
                        self.file_util.build_file_item(entry.path, depth=depth)
                    )
            except OSError as error:
                issues.append(FileScanIssue(entry.path, str(error)))
                if self.file_util.log_util:
                    self.file_util.log_util.error(
                        f"Failed to inspect {entry.path}: {error}"
                    )
            except Exception as error:  # noqa: BLE001 - scan must survive bad entry
                issues.append(FileScanIssue(entry.path, str(error)))
                if self.file_util.log_util:
                    self.file_util.log_util.error(
                        f"Failed to inspect {entry.path}: {error}"
                    )

        if callback:
            callback(items)
        return items

    def spawn_async_task(
        self,
        thread: QThread,
        worker: Any,
        dispatcher: Any,
        handle: FileScanHandle | MediaRootValidationHandle,
    ) -> None:
        worker.moveToThread(thread)
        task = {
            "thread": thread,
            "worker": worker,
            "dispatcher": dispatcher,
            "handle": handle,
        }
        with self._scan_lock:
            self.active_tasks.append(task)

        thread.started.connect(worker.run)
        worker.completed.connect(
            dispatcher.set_completed, Qt.ConnectionType.DirectConnection
        )
        worker.failed.connect(dispatcher.set_failed, Qt.ConnectionType.DirectConnection)
        worker.cancelled.connect(
            dispatcher.set_cancelled, Qt.ConnectionType.DirectConnection
        )
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(dispatcher.dispatch)
        thread.finished.connect(thread.deleteLater)
        try:
            thread.start()
        except Exception:
            self.forget_task(thread)
            worker.deleteLater()
            dispatcher.deleteLater()
            thread.deleteLater()
            raise

    def forget_task(self, thread: QThread) -> None:
        with self._scan_lock:
            self.active_tasks = [
                task for task in self.active_tasks if task["thread"] is not thread
            ]

    def close(
        self,
        timeout_ms: int = FILESYSTEM_TASK_SHUTDOWN_TIMEOUT_MS,
    ) -> tuple[QThread, ...]:
        """Cancel and join filesystem tasks before dependencies are released."""
        if self.closed:
            with self._scan_lock:
                return tuple(task["thread"] for task in self.active_tasks)
        self.closed = True
        with self._scan_lock:
            tasks = list(self.active_tasks)
        for task in tasks:
            task["handle"].cancel()
        deadline = time.monotonic() + timeout_ms / 1000
        overdue: list[QThread] = []
        for task in tasks:
            thread = task["thread"]
            try:
                if not thread.isRunning():
                    continue
                remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
                if not thread.wait(remaining_ms):
                    overdue.append(thread)
                else:
                    task["dispatcher"].dispatch()
            except RuntimeError:
                continue
        return tuple(overdue)
