from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot

from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_scan_handle import FileScanHandle
from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.file_util_worker_host_protocol import (
    FileUtilWorkerHost,
)


class FileUtilScanWorker(QObject):
    completed = Signal(object)
    failed = Signal(object)
    cancelled = Signal()
    finished = Signal()

    def __init__(
        self,
        file_util: FileUtilWorkerHost,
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
