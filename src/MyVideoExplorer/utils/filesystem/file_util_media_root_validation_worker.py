from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QObject, Signal, Slot

from MyVideoExplorer.utils.filesystem.file_util_worker_host_protocol import (
    FileUtilWorkerHost,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)


class FileUtilMediaRootValidationWorker(QObject):
    completed = Signal(object)
    failed = Signal(object)
    cancelled = Signal()
    finished = Signal()

    def __init__(
        self,
        file_util: FileUtilWorkerHost,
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
