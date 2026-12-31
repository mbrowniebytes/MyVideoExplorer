from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal, Slot

from MyVideoExplorer.compare.compare_db_import_worker import CompareDbImportWorker
from MyVideoExplorer.compare.compare_page_worker import ComparePageWorker
from MyVideoExplorer.compare.compare_service import CompareService

__all__ = ["CompareDbImportWorker", "ComparePageWorker", "CompareWorker"]


class CompareWorker(QThread):
    """Background worker for running media comparisons."""

    progress = Signal(int, int, str)

    def __init__(
        self,
        local_db_path: Path,
        compare_db_path: Path,
    ) -> None:
        """Initialize the compare worker.

        Args:
            local_db_path: Path to the local DuckDB database.
            compare_db_path: Path to the imported compare database.
        """
        super().__init__()
        self._local_db_path = local_db_path
        self._compare_db_path = compare_db_path
        self.result_count: int | None = None
        self.error: str | None = None

    def run(self) -> None:
        """Execute the comparison in the background."""
        try:
            self.progress.emit(0, 1, "Loading local database...")
            service = CompareService()
            count = service.run_comparison(
                self._local_db_path,
                self._compare_db_path,
            )
            self.progress.emit(1, 1, "Comparison complete.")
        except Exception as e:  # noqa: BLE001 - worker boundary, reports to UI
            self.error = str(e)
        else:
            self.result_count = count

    def retain_until_finished(self) -> None:
        """Keep the thread alive if its owning widget is closed mid-comparison."""
        _ACTIVE_COMPARE_WORKERS.add(self)
        self.finished.connect(self._release_after_finish)

    @Slot()
    def _release_after_finish(self) -> None:
        _ACTIVE_COMPARE_WORKERS.discard(self)
        self.deleteLater()


_ACTIVE_COMPARE_WORKERS: set[CompareWorker] = set()
