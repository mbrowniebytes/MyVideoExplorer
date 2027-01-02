from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QThread

from MyVideoExplorer.utils.filesystem.file_util_async_scan_manager import (
    FileUtilAsyncScanManager,
)
from MyVideoExplorer.utils.filesystem.file_util_media_root_validation_dispatcher import (
    FileUtilMediaRootValidationDispatcher,
)
from MyVideoExplorer.utils.filesystem.file_util_media_root_validation_worker import (
    FileUtilMediaRootValidationWorker,
)
from MyVideoExplorer.utils.filesystem.file_util_worker_host_protocol import (
    FileUtilWorkerHost,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_issue import (
    MediaRootValidationIssue,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_result import (
    MediaRootValidationResult,
)


class FileUtilMediaRootValidator:
    """Validate configured media roots and dispatch asynchronous results."""

    def __init__(
        self,
        file_util: FileUtilWorkerHost,
        task_manager: FileUtilAsyncScanManager,
    ) -> None:
        self.file_util = file_util
        self.task_manager = task_manager

    def validate_media_roots_async(
        self,
        paths: Sequence[str],
        on_complete: Callable[[MediaRootValidationResult], None] | None = None,
        *,
        on_error: Callable[[Exception], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
    ) -> MediaRootValidationHandle:
        """Classify configured roots on a worker thread."""
        if self.task_manager.closed:
            raise RuntimeError("FileUtil is closed")
        normalized_paths = tuple(
            self.file_util.path_utils.normalize_path(path) for path in paths
        )
        thread = QThread()
        handle = MediaRootValidationHandle()
        worker = FileUtilMediaRootValidationWorker(
            self.file_util, normalized_paths, handle
        )
        dispatcher = FileUtilMediaRootValidationDispatcher(
            self.file_util,
            thread,
            handle,
            on_complete,
            on_error,
            on_cancelled,
        )
        self.task_manager.spawn_async_task(thread, worker, dispatcher, handle)
        return handle

    def is_media_root(self, path: str) -> bool:
        return Path(path).is_dir()

    def validate_media_roots(
        self, paths: Sequence[str], handle: MediaRootValidationHandle
    ) -> MediaRootValidationResult:
        valid_roots: list[str] = []
        invalid_roots: list[str] = []
        issues: list[MediaRootValidationIssue] = []

        for path in paths:
            if handle.is_cancelled:
                break
            if not path:
                invalid_roots.append(path)
                continue
            try:
                if self.file_util._is_media_root(path):
                    valid_roots.append(path)
                else:
                    invalid_roots.append(path)
            except OSError as error:
                invalid_roots.append(path)
                issues.append(MediaRootValidationIssue(path, str(error)))

        return MediaRootValidationResult(
            tuple(valid_roots), tuple(invalid_roots), tuple(issues)
        )
