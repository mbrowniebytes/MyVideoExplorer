from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from threading import Event, Lock
from typing import Protocol


class InterruptibleConnection(Protocol):
    def interrupt(self) -> None: ...


class QueryCancelledError(Exception):
    """Raised when a query operation observes a cancellation request."""


class QueryCancellation:
    """Share cancellation state and interrupt currently executing DB queries."""

    def __init__(self) -> None:
        self._cancelled = Event()
        self._lock = Lock()
        self._connections: dict[int, InterruptibleConnection] = {}

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise QueryCancelledError("Query was cancelled")

    def cancel(self) -> None:
        errors: list[Exception] = []
        with self._lock:
            self._cancelled.set()
            for connection in self._connections.values():
                try:
                    connection.interrupt()
                except Exception as error:  # noqa: BLE001 - collect per-connection
                    errors.append(error)
        if errors:
            raise ExceptionGroup("Unable to interrupt active queries", errors)

    @contextmanager
    def register_connection(
        self, connection: InterruptibleConnection
    ) -> Generator[None]:
        connection_id = id(connection)
        with self._lock:
            if self._cancelled.is_set():
                raise QueryCancelledError("Query was cancelled")
            self._connections[connection_id] = connection
        try:
            self.raise_if_cancelled()
            yield
        finally:
            with self._lock:
                self._connections.pop(connection_id, None)
