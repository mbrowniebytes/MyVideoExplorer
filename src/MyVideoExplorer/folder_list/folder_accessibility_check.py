from __future__ import annotations

from collections.abc import Callable
from threading import Event

from PySide6.QtCore import QRunnable

from MyVideoExplorer.folder_list.folder_accessibility_signals import (
    FolderAccessibilitySignals,
)
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class FolderAccessibilityCheck(QRunnable):
    def __init__(
        self,
        generation: int,
        paths: list[str],
        checker: Callable[[str], bool] | None = None,
        cancellation: Event | None = None,
    ) -> None:
        super().__init__()
        self.generation = generation
        self.paths = paths
        self.checker = checker or FileUtils.is_dir_accessible
        self.cancellation = cancellation or Event()
        self.signals = FolderAccessibilitySignals()

    def cancel(self) -> None:
        self.cancellation.set()

    def run(self) -> None:
        results: dict[str, bool] = {}
        for path in self.paths:
            if self.cancellation.is_set():
                break
            try:
                results[path] = self.checker(path)
            except OSError, ValueError:
                results[path] = False
            if self.cancellation.is_set():
                break
        self.signals.completed.emit(self.generation, results)
