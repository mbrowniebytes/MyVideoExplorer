from __future__ import annotations

import logging
import time
import weakref
from collections.abc import Callable

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.db.query_cancellation import QueryCancellation

logger = logging.getLogger(__name__)
_ACTIVE_WORKERS: set[DbFilterWorker] = set()


class DbFilterWorker(QThread):
    """Run a database filter operation without blocking the GUI thread."""

    completed = Signal(int, object)
    failed = Signal(int, str)

    def __init__(
        self,
        request_id: int,
        operation: Callable[[QueryCancellation], object],
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self._operation = operation
        self.cancellation = QueryCancellation()

    def cancel(self) -> None:
        """Cancel cooperatively and interrupt a currently executing query."""
        self.requestInterruption()
        try:
            self.cancellation.cancel()
        except Exception:
            logger.exception("Unable to interrupt database filter query")

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            result = self._operation(self.cancellation)
        except Exception as error:
            if not self.cancellation.cancelled and not self.isInterruptionRequested():
                logger.exception("Database filter query failed")
                self.failed.emit(self.request_id, str(error))
            return
        if not self.cancellation.cancelled and not self.isInterruptionRequested():
            self.completed.emit(self.request_id, result)


def retain_db_filter_worker(worker: DbFilterWorker) -> None:
    """Keep an unparented worker alive until its thread has finished."""
    _ACTIVE_WORKERS.add(worker)
    worker_reference = weakref.ref(worker)

    def release_worker() -> None:
        completed_worker = worker_reference()
        if completed_worker is not None:
            _ACTIVE_WORKERS.discard(completed_worker)

    worker.finished.connect(release_worker)


def cancel_active_db_filter_workers(
    timeout_ms: int = 2000,
) -> tuple[DbFilterWorker, ...]:
    """Cancel and bounded-wait for every retained database filter worker."""
    workers = tuple(_ACTIVE_WORKERS)
    for worker in workers:
        worker.cancel()

    deadline = time.monotonic() + max(0, timeout_ms) / 1000
    overdue: list[DbFilterWorker] = []
    for worker in workers:
        remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
        try:
            if not worker.wait(remaining_ms):
                overdue.append(worker)
        except RuntimeError:
            continue
    return tuple(overdue)
