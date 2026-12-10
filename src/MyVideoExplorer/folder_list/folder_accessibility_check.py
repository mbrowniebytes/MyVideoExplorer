from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class FolderAccessibilitySignals(QObject):
    completed = Signal(int, object)


class FolderAccessibilityCheck(QRunnable):
    def __init__(
        self,
        generation: int,
        paths: list[str],
        checker: Callable[[str], bool] | None = None,
    ) -> None:
        super().__init__()
        self.generation = generation
        self.paths = paths
        self.checker = checker or FileUtils.is_dir_accessible
        self.signals = FolderAccessibilitySignals()

    def run(self) -> None:
        results: dict[str, bool] = {}
        for path in self.paths:
            try:
                results[path] = self.checker(path)
            except OSError, ValueError:
                results[path] = False
        self.signals.completed.emit(self.generation, results)
