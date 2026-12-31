from __future__ import annotations

from PySide6.QtCore import QRunnable

from MyVideoExplorer.media_nav_search.media_nav_search_tag_store import (
    SearchTagStoreProtocol,
)
from MyVideoExplorer.media_nav_search.tag_counts_result import _TagCountsResult
from MyVideoExplorer.media_nav_search.tag_counts_worker_signals import (
    _TagCountsWorkerSignals,
)


class _TagCountsWorker(QRunnable):
    def __init__(self, tag_store: SearchTagStoreProtocol, generation: int) -> None:
        super().__init__()
        self.tag_store = tag_store
        self.generation = generation
        self.signals = _TagCountsWorkerSignals()

    def run(self) -> None:
        try:
            result = _TagCountsResult(
                self.generation, counts=self.tag_store.get_tag_counts()
            )
        except Exception as error:  # noqa: BLE001 - counts have a UI fallback
            result = _TagCountsResult(self.generation, error=str(error))
        self.signals.completed.emit(result)
