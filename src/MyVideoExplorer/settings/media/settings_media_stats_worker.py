from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.db.media_database_service import MediaDatabaseService

logger = logging.getLogger(__name__)


class SettingsMediaStatsWorker(QThread):
    completed = Signal(int, object)
    failed = Signal(int, str)
    cancelled = Signal(int)

    def __init__(
        self,
        db_path: str,
        media_path: str,
        generation: int,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        super().__init__()
        self._db_path = db_path
        self._media_path = media_path
        self._generation = generation
        self._db_service = db_service

    def run(self) -> None:
        try:
            db_util = (
                DbScanUtil(self._db_path, db_service=self._db_service)
                if self._db_service is not None
                else DbScanUtil(self._db_path)
            )
            stats = db_util.get_stats(self._media_path)
        except Exception as error:
            logger.exception(
                "Unable to read media stats from %s for %s",
                self._db_path,
                self._media_path,
            )
            self.failed.emit(self._generation, str(error))
            return

        if self.isInterruptionRequested():
            self.cancelled.emit(self._generation)
            return
        self.completed.emit(self._generation, stats)
