from __future__ import annotations

import threading
from collections.abc import Generator
from contextlib import contextmanager

import duckdb

from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class MediaDatabaseService:
    """Provide serialized, consistently configured connections per media DB."""

    def __init__(self, path_utils: FileUtils | None = None) -> None:
        self._path_utils = path_utils or FileUtils()
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    def lock(self, db_path: str) -> threading.RLock:
        path = self._normalize_path(db_path)
        key = self._path_utils.path_identity(path)
        with self._locks_guard:
            return self._locks.setdefault(key, threading.RLock())

    def open(self, db_path: str) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(self._normalize_path(db_path), read_only=False)

    @contextmanager
    def connect(self, db_path: str) -> Generator[duckdb.DuckDBPyConnection]:
        with self.lock(db_path):
            connection = self.open(db_path)
            try:
                yield connection
            finally:
                connection.close()

    def _normalize_path(self, db_path: str) -> str:
        resolved_path = self._path_utils.resolve_path(db_path)
        return self._path_utils.normalize_path(resolved_path)
