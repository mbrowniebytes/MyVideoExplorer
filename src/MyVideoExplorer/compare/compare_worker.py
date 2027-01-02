from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal, Slot

from MyVideoExplorer.compare.compare_db_import_worker import CompareDbImportWorker
from MyVideoExplorer.compare.compare_page_worker import ComparePageWorker
from MyVideoExplorer.compare.compare_service import CompareService, ComparisonCancelled

__all__ = ["CompareDbImportWorker", "ComparePageWorker", "CompareWorker"]

COMPARE_WORKER_SHUTDOWN_TIMEOUT_MS = 2000
_logger = logging.getLogger(__name__)


class CompareWorker(QThread):
    """Background worker for running media comparisons."""

    progress = Signal(int, int, str)

    def __init__(
        self,
        local_db_path: Path,
        compare_db_path: Path,
    ) -> None:
        """Initialize the compare worker.

        Args:
            local_db_path: Path to the local DuckDB database.
            compare_db_path: Path to the imported compare database.
        """
        super().__init__()
        self._local_db_path = local_db_path
        self._compare_db_path = compare_db_path
        self.result_count: int | None = None
        self.error: str | None = None
        self.was_cancelled = False

    def cancel(self) -> None:
        """Request cooperative cancellation of the comparison."""
        self.requestInterruption()

    def run(self) -> None:
        """Execute the comparison in the background."""
        try:
            self.progress.emit(0, 1, "Loading local database...")
            service = CompareService()
            count = service.run_comparison(
                self._local_db_path,
                self._compare_db_path,
                cancel_requested=self.isInterruptionRequested,
            )
            if self.isInterruptionRequested():
                self.was_cancelled = True
                return
            self.progress.emit(1, 1, "Comparison complete.")
        except ComparisonCancelled:
            self.was_cancelled = True
            return
        except Exception as e:  # noqa: BLE001 - worker boundary, reports to UI
            if self.isInterruptionRequested():
                self.was_cancelled = True
                return
            self.error = str(e)
        else:
            self.result_count = count

    def retain_until_finished(self) -> None:
        """Keep the thread alive if its owning widget is closed mid-comparison."""
        _ACTIVE_COMPARE_WORKERS.add(self)
        self.finished.connect(self._release_after_finish)

    @Slot()
    def _release_after_finish(self) -> None:
        _ACTIVE_COMPARE_WORKERS.discard(self)
        self.deleteLater()


_ACTIVE_COMPARE_WORKERS: set[CompareWorker] = set()


def cancel_active_compare_workers(
    timeout_ms: int = COMPARE_WORKER_SHUTDOWN_TIMEOUT_MS,
) -> tuple[CompareWorker, ...]:
    """Cancel retained comparisons and wait up to one shared shutdown deadline."""
    deadline = time.monotonic() + timeout_ms / 1000
    workers = tuple(_ACTIVE_COMPARE_WORKERS)
    for worker in workers:
        try:
            if worker.isRunning():
                worker.cancel()
        except RuntimeError:
            continue

    overdue: list[CompareWorker] = []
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
            "%s comparison worker(s) exceeded shutdown timeout", len(overdue)
        )
    return tuple(overdue)
