from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.models.ffprobe_stats import FfprobeStats
from MyVideoExplorer.utils.media.ffprobe_util import FfprobeUtil

logger = logging.getLogger(__name__)


class SettingsMetaStatsWorker(QThread):
    completed = Signal(int, str, object)
    failed = Signal(int, str, str)
    cancelled = Signal(int, str)

    def __init__(
        self,
        ffmpeg_folder: str,
        db_path: str,
        generation: int,
        label: str,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        super().__init__()
        self._ffmpeg_folder = ffmpeg_folder
        self._db_path = db_path
        self._generation = generation
        self._label = label
        self._db_service = db_service

    def run(self) -> None:
        try:
            ffprobe_util = (
                FfprobeUtil(
                    self._ffmpeg_folder, self._db_path, db_service=self._db_service
                )
                if self._db_service is not None
                else FfprobeUtil(self._ffmpeg_folder, self._db_path)
            )
            stats: FfprobeStats | None = ffprobe_util.get_stats()
        except Exception as error:
            logger.exception("Unable to read Meta statistics for %s", self._label)
            self.failed.emit(self._generation, self._label, str(error))
            return

        if self.isInterruptionRequested():
            self.cancelled.emit(self._generation, self._label)
            return
        self.completed.emit(self._generation, self._label, stats)
