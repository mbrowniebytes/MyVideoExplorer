from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Slot

from MyVideoExplorer.compare.compare_service import CompareService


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


_ACTIVE_COMPARE_DB_IMPORT_WORKERS: set[CompareDbImportWorker] = set()
