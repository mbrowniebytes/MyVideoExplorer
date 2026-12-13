from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.utils.filesystem.file_util import FileUtil


class ImageScanWorker(QThread):
    """Discover image/poster paths for one folder without blocking the GUI thread."""

    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        file_util: FileUtil,
        folder_path: str,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self.file_util = file_util
        self.folder_path = folder_path
        self.cancel_event = cancel_event

    def cancel(self) -> None:
        self.requestInterruption()
        self.cancel_event.set()

    def run(self) -> None:
        if self.isInterruptionRequested() or self.cancel_event.is_set():
            self.cancelled.emit()
            return
        try:
            images, poster_path = self.file_util.get_images_from_folder(
                self.folder_path
            )
        except Exception as error:  # noqa: BLE001 - worker boundary, emits to UI
            if not self.isInterruptionRequested() and not self.cancel_event.is_set():
                self.failed.emit(str(error))
            return
        if self.isInterruptionRequested() or self.cancel_event.is_set():
            self.cancelled.emit()
            return
        self.completed.emit((images, poster_path))
