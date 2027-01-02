from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from pathlib import Path
from threading import Event
from typing import Any, Protocol

from PySide6.QtCore import QThread

from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.file_util_type import FileUtilType
from MyVideoExplorer.utils.filesystem.file_utils import FileUtils
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_result import (
    MediaRootValidationResult,
)


class FileUtilWorkerHost(Protocol):
    log_util: Any
    path_utils: FileUtils
    file_type: FileUtilType
    scan_delay_seconds: float

    @property
    def _closed(self) -> bool: ...

    def _scan_directory(
        self,
        path: Path,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> list[os.DirEntry[str]]: ...

    def _raise_if_cancelled(
        self, cancellation_probe: Callable[[], bool] | None
    ) -> None: ...

    def build_folder_item(self, path: str, depth: int = 0) -> FileUtilModel: ...

    def build_file_item(self, path: str, depth: int = 0) -> FileUtilModel: ...

    def is_image_file(self, path: str) -> bool: ...

    def _is_media_root(self, path: str) -> bool: ...

    def _get_files_from_path(
        self,
        path: str,
        depth: int = 0,
        callback: Callable[[list[FileUtilModel]], None] | None = None,
        *,
        issues: list[FileScanIssue] | None = None,
        cancel_event: Event | None = None,
    ) -> list[FileUtilModel]: ...

    def _validate_media_roots(
        self, paths: Sequence[str], handle: MediaRootValidationHandle
    ) -> MediaRootValidationResult: ...

    def _forget_task(self, thread: QThread) -> None: ...
