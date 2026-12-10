from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QThread, Signal, Slot

from MyVideoExplorer.reports.report_media_compare import write_media_compare_report

logger = logging.getLogger(__name__)


class MediaCompareReportWorker(QThread):
    """Generate a media comparison report without blocking the GUI thread."""

    completed = Signal()
    failed = Signal(str)

    def __init__(self, compare_db_path: Path, destination_path: Path) -> None:
        super().__init__()
        self._compare_db_path = compare_db_path
        self._destination_path = destination_path
        self.error: str | None = None

    def run(self) -> None:
        try:
            write_media_compare_report(
                self._compare_db_path,
                self._destination_path,
            )
        except Exception as error:
            self.error = str(error)
            logger.exception("Media comparison report generation failed")
            self.failed.emit(self.error)
        else:
            self.completed.emit()

    def retain_until_finished(self) -> None:
        """Keep the worker alive if its owning widget closes before completion."""
        _ACTIVE_MEDIA_COMPARE_REPORT_WORKERS.add(self)
        self.finished.connect(self._release_after_finish)

    @Slot()
    def _release_after_finish(self) -> None:
        _ACTIVE_MEDIA_COMPARE_REPORT_WORKERS.discard(self)
        self.deleteLater()


_ACTIVE_MEDIA_COMPARE_REPORT_WORKERS: set[MediaCompareReportWorker] = set()
