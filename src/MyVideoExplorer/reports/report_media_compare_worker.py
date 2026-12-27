from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal, Slot

from MyVideoExplorer.reports.report_media_compare import (
    ReportExportCancelled,
    write_media_compare_report,
)

logger = logging.getLogger(__name__)
REPORT_WORKER_SHUTDOWN_TIMEOUT_MS = 2000


class MediaCompareReportWorker(QThread):
    """Generate a media comparison report without blocking the GUI thread."""

    completed = Signal()
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, compare_db_path: Path, destination_path: Path) -> None:
        super().__init__()
        self._compare_db_path = compare_db_path
        self._destination_path = destination_path
        self.error: str | None = None
        self.was_cancelled = False

    def run(self) -> None:
        try:
            write_media_compare_report(
                self._compare_db_path,
                self._destination_path,
                cancel_requested=self.isInterruptionRequested,
            )
        except ReportExportCancelled:
            self.was_cancelled = True
            self.cancelled.emit()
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


def cancel_active_media_compare_reports(
    timeout_ms: int = REPORT_WORKER_SHUTDOWN_TIMEOUT_MS,
) -> tuple[MediaCompareReportWorker, ...]:
    """Request report cancellation and wait a bounded time for temp cleanup."""
    deadline = time.monotonic() + timeout_ms / 1000
    overdue: list[MediaCompareReportWorker] = []
    workers = tuple(_ACTIVE_MEDIA_COMPARE_REPORT_WORKERS)
    for worker in workers:
        try:
            if not worker.isRunning():
                continue
            worker.requestInterruption()
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if not worker.wait(remaining_ms):
                overdue.append(worker)
        except RuntimeError:
            continue
    if overdue:
        logger.warning(
            "%s media comparison report worker(s) exceeded shutdown timeout",
            len(overdue),
        )
    return tuple(overdue)
