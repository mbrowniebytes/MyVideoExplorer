from __future__ import annotations

import traceback
from collections.abc import Callable

from PySide6.QtCore import QObject, QThread, Signal

from MyVideoExplorer.db.query_cancellation import QueryCancellation


class AppOperationWorker(QThread):
    """Run one app operation without blocking the GUI thread."""

    completed = Signal(str, int, object)
    failed = Signal(str, int, str, str)

    def __init__(
        self,
        operation_type: str,
        request_id: int,
        operation: Callable[[QueryCancellation], object],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.operation_type = operation_type
        self.request_id = request_id
        self._operation = operation
        self.cancellation = QueryCancellation()

    def cancel(self) -> None:
        """Request cooperative cancellation and interrupt active DB queries."""
        self.requestInterruption()
        self.cancellation.cancel()

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            result = self._operation(self.cancellation)
        except Exception as error:  # noqa: BLE001 - worker boundary, emits to UI
            if not self.cancellation.cancelled and not self.isInterruptionRequested():
                diagnostic = "".join(
                    traceback.format_exception(
                        type(error),
                        error,
                        error.__traceback__,
                    )
                )
                self.failed.emit(
                    self.operation_type,
                    self.request_id,
                    str(error),
                    diagnostic,
                )
            return
        if not self.cancellation.cancelled and not self.isInterruptionRequested():
            self.completed.emit(self.operation_type, self.request_id, result)
