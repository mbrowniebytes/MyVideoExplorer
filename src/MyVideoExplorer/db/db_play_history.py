from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.models.play_history import PlayHistory
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class DbPlayHistory:
    def __init__(
        self,
        settings_state: Any,
        path_utils: FileUtils | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        self.settings_state = settings_state
        self.path_utils = path_utils or FileUtils()
        self.db_service = db_service or MediaDatabaseService(self.path_utils)

    def get_history(self, file_path: str) -> PlayHistory | None:
        db_path = self._get_db_path(file_path)
        if (
            db_path is None
            or not Path(self.path_utils.normalize_path(db_path)).exists()
        ):
            return None

        DbMigrations(db_path, db_service=self.db_service).run_migrations()
        posix_path = self.path_utils.normalize_path(file_path)
        with self.db_service.connect(db_path) as con:
            result = con.execute(
                "SELECT qty_played, last_played FROM media_file WHERE "
                f"{self._file_path_predicate()}",
                self._file_path_parameters(posix_path),
            ).fetchone()

        if result is None:
            return None
        return PlayHistory(qty_played=result[0], last_played=result[1])

    def record_playback(self, file_path: str) -> bool:
        posix_path = self.path_utils.normalize_path(file_path)
        return self._update(
            file_path,
            "UPDATE media_file SET qty_played = qty_played + 1, "
            f"last_played = CURRENT_DATE WHERE {self._file_path_predicate()} "
            "RETURNING file_path",
            self._file_path_parameters(posix_path),
        )

    def set_qty_played(self, file_path: str, qty_played: int) -> bool:
        posix_path = self.path_utils.normalize_path(file_path)
        return self._update(
            file_path,
            f"UPDATE media_file SET qty_played = ? WHERE {self._file_path_predicate()} "
            "RETURNING file_path",
            (qty_played, *self._file_path_parameters(posix_path)),
        )

    def set_last_played(self, file_path: str, last_played: date | None) -> bool:
        posix_path = self.path_utils.normalize_path(file_path)
        return self._update(
            file_path,
            f"UPDATE media_file SET last_played = ? WHERE {self._file_path_predicate()} "
            "RETURNING file_path",
            (last_played, *self._file_path_parameters(posix_path)),
        )

    @staticmethod
    def _file_path_predicate() -> str:
        return "lower(file_path) = lower(?)" if os.name == "nt" else "file_path = ?"

    @staticmethod
    def _file_path_parameters(file_path: str) -> tuple[str, ...]:
        return (file_path,)

    def _update(self, file_path: str, query: str, parameters: tuple) -> bool:
        db_path = self._get_db_path(file_path)
        if (
            db_path is None
            or not Path(self.path_utils.normalize_path(db_path)).exists()
        ):
            return False

        DbMigrations(db_path, db_service=self.db_service).run_migrations()
        with (
            self.db_service.connect(db_path) as con,
            transaction(con),
        ):
            updated = con.execute(query, parameters).fetchone()

        return updated is not None

    def _get_db_path(self, file_path: str) -> str | None:
        target_path = self.path_utils.resolve_path(file_path)
        matching_configs: list[tuple[int, dict[str, Any]]] = []
        for config in self.settings_state.media_configs:
            configured_path = str(config.get("path", ""))
            if not configured_path:
                continue
            root_path = self.path_utils.resolve_path(configured_path)
            if not self.path_utils.is_same_or_descendant(target_path, root_path):
                continue
            matching_configs.append((self.path_utils.depth(root_path), config))

        if not matching_configs:
            return None
        config = max(matching_configs, key=lambda item: item[0])[1]
        return self.settings_state.get_db_path(config)
