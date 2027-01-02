from __future__ import annotations

from PySide6.QtCore import QThread, Signal, Slot

from MyVideoExplorer.compare.compare_page_repository import (
    ComparePageRepository,
    ComparePageRequest,
)


class ComparePageWorker(QThread):
    """Load one paged comparison result in a background thread."""

    page_loaded = Signal(int, int, object)
    page_failed = Signal(int, str)

    def __init__(
        self,
        request_id: int,
        repository: ComparePageRepository,
        page_request: ComparePageRequest,
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self._repository = repository
        self._page_request = page_request
        self.total_count = 0
        self.rows: list[tuple] = []
        self.error: str | None = None

    def cancel(self) -> None:
        """Cancel the worker and interrupt an active DuckDB connection."""
        self.requestInterruption()
        self._repository.cancel()

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            self.total_count, self.rows = self._repository.load_page(
                self._page_request,
                self.isInterruptionRequested,
            )
        except Exception as error:  # noqa: BLE001 - worker boundary, emits to UI
            if not self.isInterruptionRequested():
                self.error = str(error)
                self.page_failed.emit(self.request_id, self.error)
            return

        if not self.isInterruptionRequested():
            self.page_loaded.emit(self.request_id, self.total_count, self.rows)

    def retain_until_finished(self) -> None:
        """Keep the thread alive if its owning model is destroyed mid-query."""
        _ACTIVE_COMPARE_PAGE_WORKERS.add(self)
        self.finished.connect(self._release_after_finish)

    @Slot()
    def _release_after_finish(self) -> None:
        _ACTIVE_COMPARE_PAGE_WORKERS.discard(self)
        self.deleteLater()


_ACTIVE_COMPARE_PAGE_WORKERS: set[ComparePageWorker] = set()
