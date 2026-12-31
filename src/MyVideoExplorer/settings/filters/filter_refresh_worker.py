from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.db.filters.db_filters import DbFilters

logger = logging.getLogger(__name__)


class FilterRefreshWorker(QThread):
    """Refresh saved filters without blocking the GUI thread.

    Processes filters sequentially. ``DbFilters.refresh_filter`` owns and closes
    each DuckDB connection as a context lifetime, so refreshes do not rely on
    timing to release database resources.
    """

    progress = Signal(int, int, str)
    updated = Signal(str)
    failed = Signal(str, str)

    def __init__(self, filter_store: DbFilters, names: list[str]) -> None:
        super().__init__()
        self.filter_store = filter_store
        self.names = names

    def run(self) -> None:
        total = len(self.names)
        for index, name in enumerate(self.names, start=1):
            if self.isInterruptionRequested():
                logger.info("Filter refresh cancelled before '%s'", name)
                return
            self.progress.emit(index, total, name)
            try:
                self.filter_store.refresh_filter(name)
            except Exception as error:
                logger.exception("Failed refreshing saved filter %s", name)
                self.failed.emit(name, str(error))
            else:
                self.updated.emit(name)
