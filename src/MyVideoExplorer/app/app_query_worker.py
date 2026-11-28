from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QThread, Signal


class AppQueryWorker(QThread):
    """Run one database-backed app query without blocking the GUI thread."""

    completed = Signal(str, int, object)
    failed = Signal(str, int, str)

    def __init__(
        self,
        query_type: str,
        request_id: int,
        operation: Callable[[], object],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.query_type = query_type
        self.request_id = request_id
        self._operation = operation

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            result = self._operation()
        except Exception as error:
            if not self.isInterruptionRequested():
                self.failed.emit(self.query_type, self.request_id, str(error))
            return
        if not self.isInterruptionRequested():
            self.completed.emit(self.query_type, self.request_id, result)
