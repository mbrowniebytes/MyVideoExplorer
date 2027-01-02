from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QThread, Slot

from MyVideoExplorer.compare.compare_service import CompareService

COMPARE_DB_IMPORT_SHUTDOWN_TIMEOUT_MS = 2000
_logger = logging.getLogger(__name__)


class CompareDbImportWorker(QThread):
    """Copy an imported comparison database without blocking the GUI thread."""

    def __init__(self, source_path: Path, media_name: str) -> None:
        super().__init__()
        self._source_path = source_path
        self.media_name = media_name
        self.destination_path: Path | None = None
        self.error: str | None = None
        self.was_cancelled = False

    def cancel(self) -> None:
        """Request cancellation before the imported database is replaced."""
        self.requestInterruption()

    def run(self) -> None:
        try:
            service = CompareService(Path())
            self.destination_path = service.import_compare_db(
                self._source_path,
                self.media_name,
                cancel_requested=self.isInterruptionRequested,
            )
            if self.isInterruptionRequested():
                self.was_cancelled = True
                self.destination_path = None
        except Exception as error:  # noqa: BLE001 - worker boundary, reports to UI
            if self.isInterruptionRequested():
                self.was_cancelled = True
                return
            self.error = str(error)

    def retain_until_finished(self) -> None:
        """Keep the worker alive if its owning tab closes before completion."""
        _ACTIVE_COMPARE_DB_IMPORT_WORKERS.add(self)
        self.finished.connect(self._release_after_finish)

    @Slot()
    def _release_after_finish(self) -> None:
        _ACTIVE_COMPARE_DB_IMPORT_WORKERS.discard(self)
        self.deleteLater()


_ACTIVE_COMPARE_DB_IMPORT_WORKERS: set[CompareDbImportWorker] = set()


def cancel_active_compare_db_import_workers(
    timeout_ms: int = COMPARE_DB_IMPORT_SHUTDOWN_TIMEOUT_MS,
) -> tuple[CompareDbImportWorker, ...]:
    """Cancel retained imports and wait up to one shared shutdown deadline."""
    deadline = time.monotonic() + timeout_ms / 1000
    workers = tuple(_ACTIVE_COMPARE_DB_IMPORT_WORKERS)
    for worker in workers:
        try:
            if worker.isRunning():
                worker.cancel()
        except RuntimeError:
            continue

    overdue: list[CompareDbImportWorker] = []
    for worker in workers:
        try:
            if not worker.isRunning():
                continue
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            if not worker.wait(remaining_ms):
                overdue.append(worker)
        except RuntimeError:
            continue
    if overdue:
        _logger.warning(
            "%s comparison import worker(s) exceeded shutdown timeout",
            len(overdue),
        )
    return tuple(overdue)
