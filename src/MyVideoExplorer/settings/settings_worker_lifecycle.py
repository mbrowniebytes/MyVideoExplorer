from __future__ import annotations

import logging
import weakref

from PySide6.QtCore import QThread

_ACTIVE_WORKERS: set[QThread] = set()
SETTINGS_WORKER_SHUTDOWN_TIMEOUT_MS = 2000
logger = logging.getLogger(__name__)


def retain_background_worker(worker: QThread) -> None:
    """Keep a running worker alive independently of its owning settings widget."""
    parent = worker.parent()
    if parent is not None:
        worker.setParent(None)
    _ACTIVE_WORKERS.add(worker)
    worker_reference = weakref.ref(worker)

    def release_worker() -> None:
        completed_worker = worker_reference()
        if completed_worker is not None:
            _ACTIVE_WORKERS.discard(completed_worker)

    worker.finished.connect(release_worker)


def interrupt_background_workers(
    timeout_ms: int = SETTINGS_WORKER_SHUTDOWN_TIMEOUT_MS,
) -> tuple[QThread, ...]:
    """Request cancellation and wait briefly for every retained settings worker."""
    overdue: list[QThread] = []
    for worker in tuple(_ACTIVE_WORKERS):
        try:
            if worker.isRunning():
                worker.requestInterruption()
                if not worker.wait(timeout_ms):
                    overdue.append(worker)
                    logger.warning(
                        "Settings worker %s exceeded shutdown timeout",
                        worker.__class__.__name__,
                    )
        except RuntimeError:
            continue
    return tuple(overdue)
