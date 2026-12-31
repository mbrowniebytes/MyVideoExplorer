from __future__ import annotations

import threading


class FileUtilTaskHandle:
    """Cooperative cancellation token for a background filesystem task."""

    def __init__(self) -> None:
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()
