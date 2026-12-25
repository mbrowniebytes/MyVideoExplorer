from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
from PySide6.QtCore import QThread, Signal, Slot

from MyVideoExplorer.compare.compare_service import CompareService


class ComparePageWorker(QThread):
    """Load one paged comparison result in a background thread."""

    page_loaded = Signal(int, int, object)
    page_failed = Signal(int, str)

    def __init__(
        self,
        request_id: int,
        compare_db_path: Path,
        count_query: str,
        count_params: list[Any],
        page_query: str,
        page_params: list[Any],
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self._compare_db_path = compare_db_path
        self._count_query = count_query
        self._count_params = count_params
        self._page_query = page_query
        self._page_params = page_params
        self.total_count = 0
        self.rows: list[tuple] = []
        self.error: str | None = None
        self._connection: duckdb.DuckDBPyConnection | None = None

    def cancel(self) -> None:
        """Cancel the worker and interrupt an active DuckDB connection."""
        self.requestInterruption()
        connection = self._connection
        if connection is not None:
            try:
                connection.interrupt()
            except Exception:  # noqa: BLE001 - best-effort interrupt on cancel
                pass

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            connection = duckdb.connect(str(self._compare_db_path))
            self._connection = connection
            try:
                count_row = connection.execute(
                    self._count_query, self._count_params
                ).fetchone()
                self.total_count = int(count_row[0]) if count_row else 0
                if self.isInterruptionRequested():
                    return
                self.rows = connection.execute(
                    self._page_query, self._page_params
                ).fetchall()
            finally:
                self._connection = None
                connection.close()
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


class CompareDbImportWorker(QThread):
    """Copy an imported comparison database without blocking the GUI thread."""

    def __init__(self, source_path: Path, media_name: str) -> None:
        super().__init__()
        self._source_path = source_path
        self.media_name = media_name
        self.destination_path: Path | None = None
        self.error: str | None = None

    def run(self) -> None:
        try:
            service = CompareService(Path())
            self.destination_path = service.import_compare_db(
                self._source_path, self.media_name
            )
        except Exception as error:  # noqa: BLE001 - worker boundary, reports to UI
            self.error = str(error)

    def retain_until_finished(self) -> None:
        """Keep the worker alive if its owning tab closes before completion."""
        _ACTIVE_COMPARE_DB_IMPORT_WORKERS.add(self)
        self.finished.connect(self._release_after_finish)

    @Slot()
    def _release_after_finish(self) -> None:
        _ACTIVE_COMPARE_DB_IMPORT_WORKERS.discard(self)
        self.deleteLater()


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
_ACTIVE_COMPARE_PAGE_WORKERS: set[ComparePageWorker] = set()
_ACTIVE_COMPARE_DB_IMPORT_WORKERS: set[CompareDbImportWorker] = set()
