from __future__ import annotations

from collections.abc import Sequence
from threading import Event
from typing import Any, Protocol

from PySide6.QtCore import QThread

from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_result import (
    MediaRootValidationResult,
)


class FileUtilWorkerHost(Protocol):
    _closed: bool
    log_util: Any

    def _get_files_from_path(
        self,
        path: str,
        depth: int = 0,
        *,
        issues: list[FileScanIssue] | None = None,
        cancel_event: Event | None = None,
    ) -> list[FileUtilModel]: ...

    def _validate_media_roots(
        self, paths: Sequence[str], handle: MediaRootValidationHandle
    ) -> MediaRootValidationResult: ...

    def _forget_task(self, thread: QThread) -> None: ...
