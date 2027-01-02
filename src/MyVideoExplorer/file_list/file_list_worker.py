from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from MyVideoExplorer.utils.filesystem.file_util import (
    FileUtil,
    FileUtilScanCancelledError,
)


class FileListWorker(QThread):
    listing_ready = Signal(int, str, object)
    failed = Signal(int, str, str)

    def __init__(
        self,
        file_util: FileUtil,
        folder_path: str,
        generation: int,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.file_util = file_util
        self.folder_path = folder_path
        self.generation = generation

    def cancel(self) -> None:
        self.requestInterruption()

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            listing = self.file_util.get_child_files_result(
                self.folder_path, self.isInterruptionRequested
            )
        except FileUtilScanCancelledError:
            return
        except Exception as error:  # noqa: BLE001 - worker boundary
            if not self.isInterruptionRequested():
                self.failed.emit(self.generation, self.folder_path, str(error))
            return

        if self.isInterruptionRequested():
            return
        self.listing_ready.emit(
            self.generation,
            self.folder_path,
            (tuple(listing.items), listing.status),
        )
