from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage


class ImageDecodeWorker(QThread):
    completed = Signal(int, str, object)
    failed = Signal(int, str, str)

    def __init__(
        self, generation: int, image_path: str, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self.generation = generation
        self.image_path = image_path

    def cancel(self) -> None:
        self.requestInterruption()

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            image = QImage(self.image_path)
        except Exception as error:  # noqa: BLE001 - worker boundary
            if not self.isInterruptionRequested():
                self.failed.emit(self.generation, self.image_path, str(error))
            return

        if not self.isInterruptionRequested():
            self.completed.emit(self.generation, self.image_path, image)
