from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.db.models.ffprobe_stats import FfprobeStats
from MyVideoExplorer.utils.media.ffprobe_util import FfprobeUtil

logger = logging.getLogger(__name__)


class SettingsMetaStatsWorker(QThread):
    completed = Signal(int, str, object)
    failed = Signal(int, str, str)
    cancelled = Signal(int, str)

    def __init__(
        self, ffmpeg_folder: str, db_path: str, generation: int, label: str
    ) -> None:
        super().__init__()
        self._ffmpeg_folder = ffmpeg_folder
        self._db_path = db_path
        self._generation = generation
        self._label = label

    def run(self) -> None:
        try:
            stats: FfprobeStats | None = FfprobeUtil(
                self._ffmpeg_folder, self._db_path
            ).get_stats()
        except Exception as error:
            logger.exception("Unable to read Meta statistics for %s", self._label)
            self.failed.emit(self._generation, self._label, str(error))
            return

        if self.isInterruptionRequested():
            self.cancelled.emit(self._generation, self._label)
            return
        self.completed.emit(self._generation, self._label, stats)
