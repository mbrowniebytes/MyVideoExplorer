from __future__ import annotations

from collections.abc import Callable
from typing import cast

from PySide6.QtCore import QObject, Slot

from MyVideoExplorer.app_operations.app_operation_worker import AppOperationWorker


class AppOperationDispatcher(QObject):
    """Route worker outcomes through callbacks on its owning GUI thread."""

    def __init__(
        self,
        on_result: Callable[[str, int, object], None],
        on_error: Callable[[str, int, str, str], None],
        on_finished: Callable[[AppOperationWorker], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_result = on_result
        self._on_error = on_error
        self._on_finished = on_finished

    @Slot(str, int, object)
    def dispatch_result(
        self, operation_type: str, request_id: int, result: object
    ) -> None:
        self._on_result(operation_type, request_id, result)

    @Slot(str, int, str, str)
    def dispatch_error(
        self,
        operation_type: str,
        request_id: int,
        error: str,
        diagnostic: str,
    ) -> None:
        self._on_error(operation_type, request_id, error, diagnostic)

    @Slot()
    def dispatch_finished(self) -> None:
        worker = self.sender()
        if worker is not None:
            self._on_finished(cast(AppOperationWorker, worker))
