from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


class NfoParseWorker(QThread):
    completed = Signal(int, str, object)
    failed = Signal(int, str, str)

    def __init__(
        self,
        nfo_parse_util: NfoParseUtil,
        generation: int,
        folder_path: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.nfo_parse_util = nfo_parse_util
        self.generation = generation
        self.folder_path = folder_path

    def cancel(self) -> None:
        self.requestInterruption()

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            movie_info = self.nfo_parse_util.parse_nfo(folder_path=self.folder_path)
        except Exception as error:  # noqa: BLE001 - worker boundary
            if not self.isInterruptionRequested():
                self.failed.emit(self.generation, self.folder_path, str(error))
            return

        if not self.isInterruptionRequested():
            self.completed.emit(self.generation, self.folder_path, movie_info)
