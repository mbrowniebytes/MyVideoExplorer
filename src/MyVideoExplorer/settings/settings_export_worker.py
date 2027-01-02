from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from uuid import uuid4

import msgspec
from PySide6.QtCore import QThread, Signal

logger = logging.getLogger(__name__)


class SettingsExportWorker(QThread):
    """Export settings data to a JSON file without blocking the GUI thread.

    Accepts an immutable caller-thread snapshot and writes it atomically.
    """

    progress = Signal(int, int, str)
    failed = Signal(str)

    completed = Signal()
    cancelled = Signal()

    def __init__(self, data: dict[str, Any], file_path: Path) -> None:
        super().__init__()
        self._data = data
        self._file_path = file_path

    def run(self) -> None:
        temp_path: Path | None = None
        completed = False
        try:
            if self.isInterruptionRequested():
                self.cancelled.emit()
                return
            self.progress.emit(0, 2, "Collecting data...")
            raw = msgspec.json.encode(self._data)
            if self.isInterruptionRequested():
                self.cancelled.emit()
                return
            self.progress.emit(1, 2, "Writing file...")
            self._file_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self._file_path.parent / (
                f".{self._file_path.name}.{uuid4().hex}.tmp"
            )
            formatted = msgspec.json.format(raw, indent=4)
            temp_path.write_bytes(formatted)
            if self.isInterruptionRequested():
                self.cancelled.emit()
                return
            temp_path.replace(self._file_path)
            completed = True
            self.progress.emit(2, 2, "Export complete.")
            self.completed.emit()
        except Exception as exc:
            logger.exception("Export failed")
            self.failed.emit(str(exc))
        finally:
            if not completed and temp_path is not None and temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    logger.warning("Unable to remove partial export %s", temp_path)
