from __future__ import annotations

import weakref

from PySide6.QtCore import QThread

_ACTIVE_WORKERS: set[QThread] = set()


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


def interrupt_background_workers() -> None:
    """Request cancellation from every retained settings worker on shutdown."""
    for worker in tuple(_ACTIVE_WORKERS):
        try:
            if worker.isRunning():
                worker.requestInterruption()
        except RuntimeError:
            continue
