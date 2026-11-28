from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QObject, Slot

from MyVideoExplorer.app.app_query_worker import AppQueryWorker

if TYPE_CHECKING:
    from MyVideoExplorer.app.app_container import AppContainer


class AppQueryDispatcher(QObject):
    """Route worker outcomes to the app container on its owning GUI thread."""

    def __init__(self, container: AppContainer, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._container = container

    @Slot(str, int, object)
    def dispatch_result(self, query_type: str, request_id: int, result: object) -> None:
        self._container._on_query_worker_result(query_type, request_id, result)

    @Slot(str, int, str)
    def dispatch_error(self, query_type: str, request_id: int, error: str) -> None:
        self._container._on_query_worker_error(query_type, request_id, error)

    @Slot()
    def dispatch_finished(self) -> None:
        worker = self.sender()
        if worker is not None:
            self._container._on_query_worker_finished(cast(AppQueryWorker, worker))
