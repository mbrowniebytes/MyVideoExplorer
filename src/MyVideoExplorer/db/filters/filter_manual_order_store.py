from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.db.filters.saved_filter import ManualFilterItem
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.utils.filesystem.file_util import FileUtils

logger = logging.getLogger(__name__)


class FilterManualOrderStore:
    """Persist and reconcile manual video ordering for saved filters."""

    def __init__(
        self,
        settings_state: Any,
        db_path: Path,
        path_utils: FileUtils,
        lock: threading.Lock,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        self.settings_state = settings_state
        self.db_path = db_path
        self.path_utils = path_utils
        self._lock = lock
        self.db_service = db_service or MediaDatabaseService(path_utils)

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(self.path_utils.normalize_path(self.db_path))

    def _path_match_sql(self, column: str) -> str:
        return f"lower({column}) = lower(?)" if os.name == "nt" else f"{column} = ?"

    def _path_list_match_sql(self, column: str) -> str:
        if os.name == "nt":
            return f"lower({column}) IN (SELECT lower(unnest(?::VARCHAR[])))"
        return f"{column} IN (SELECT unnest(?::VARCHAR[]))"

    @staticmethod
    def normalize_items(
        items: list[dict[str, Any]] | list[ManualFilterItem],
    ) -> list[dict[str, Any]]:
        normalized_items = []
        for item in items:
            media_folder = str(item.get("media_folder", ""))
            rel_path = FileUtils.normalize_path(str(item.get("rel_path", "")))
            media_id = item.get("media_id")
            status = str(item.get("status", "exists"))
            if not media_folder or not rel_path:
                raise ValueError(
                    "Manual filter entries require media_folder and rel_path."
                )
            if status not in {"exists", "missing"}:
                raise ValueError(f"Invalid manual filter entry status: {status}")
            if media_id is None:
                status = "missing"
                effective_media_id = 0
            else:
                effective_media_id = int(media_id)
            normalized_items.append(
                {
                    **item,
                    "media_folder": FileUtils.normalize_path(media_folder),
                    "media_id": effective_media_id,
                    "rel_path": rel_path,
                    "status": status,
                }
            )
        return normalized_items

    def replace_manual_list(
        self,
        con: duckdb.DuckDBPyConnection,
        filter_id: int,
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        normalized_items = self.normalize_items(items)
        con.execute(
            """
            UPDATE filter_manual_list
            SET order_index = -order_index - 1
            WHERE filter_id = ?
            """,
            (filter_id,),
        )
        con.execute("DELETE FROM filter_manual_list WHERE filter_id = ?", (filter_id,))
        for order_index, item in enumerate(normalized_items, start=1):
            con.execute(
                """
                INSERT INTO filter_manual_list
                    (filter_id, order_index, media_folder, media_id, rel_path, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    filter_id,
                    order_index,
                    item["media_folder"],
                    item["media_id"],
                    item["rel_path"],
                    item["status"],
                ),
            )
        return normalized_items

    def get_manual_items(self, name: str) -> list[ManualFilterItem]:
        """Return a filter's persisted video rows in manual order."""
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT m.media_folder, m.media_id, m.rel_path, m.status
                FROM filter_manual_list AS m
                JOIN media_filters AS f ON f.filter_id = m.filter_id
                WHERE f.name = ?
                ORDER BY m.order_index
                """,
                (name,),
            ).fetchall()
        return [
            {
                "media_folder": media_folder,
                "media_id": int(media_id),
                "rel_path": rel_path,
                "status": status,
            }
            for media_folder, media_id, rel_path, status in rows
        ]

    def resolve_manual_items(
        self, items: list[ManualFilterItem]
    ) -> list[ManualFilterItem]:
        """Resolve media_id for imported manual items from media_folder and rel_path."""
        if not items:
            return items

        items_by_folder: dict[str, list[tuple[int, ManualFilterItem]]] = {}
        resolved_items: list[ManualFilterItem | None] = [None] * len(items)
        for index, item in enumerate(items):
            folder = self.path_utils.normalize_path(str(item.get("media_folder", "")))
            if not folder:
                item["media_id"] = 0
                item["status"] = "missing"
                resolved_items[index] = item
                continue
            items_by_folder.setdefault(folder, []).append((index, item))

        for folder, indexed_items in items_by_folder.items():
            root = self.path_utils.path_identity(folder)
            configs = [
                config
                for config in (getattr(self.settings_state, "media_configs", []) or [])
                if self.path_utils.path_identity(
                    self.path_utils.normalize_path(str(config.get("path", "")))
                )
                == root
            ]
            if not configs:
                logger.warning(
                    "No configured media folder matches: %s — manual items will be marked missing",
                    folder,
                )
                for index, item in indexed_items:
                    item["media_id"] = 0
                    item["status"] = "missing"
                    resolved_items[index] = item
                continue

            db_path = self.settings_state.get_db_path(configs[0])
            normalized_db_path = self.path_utils.normalize_path(db_path)
            if not Path(normalized_db_path).is_file():
                logger.warning(
                    "Media database does not exist: %s — manual items will be marked missing",
                    normalized_db_path,
                )
                for index, item in indexed_items:
                    item["media_id"] = 0
                    item["status"] = "missing"
                    resolved_items[index] = item
                continue

            file_paths: list[str] = []
            for index, item in indexed_items:
                rel_path = self.path_utils.normalize_path(str(item.get("rel_path", "")))
                full_path = self.path_utils.normalize_path(
                    f"{folder}/{rel_path.lstrip('/')}"
                )
                file_paths.append(full_path)

            with self.db_service.connect(normalized_db_path) as media_con:
                resolved_rows = media_con.execute(
                    f"""
                    SELECT id, file_path
                    FROM media_file
                    WHERE {self._path_list_match_sql("file_path")}
                    """,
                    (file_paths,),
                ).fetchall()

            resolved_map = {
                self.path_utils.path_identity(
                    self.path_utils.normalize_path(file_path)
                ): int(media_id)
                for media_id, file_path in resolved_rows
            }

            for index, item in indexed_items:
                rel_path = self.path_utils.normalize_path(str(item.get("rel_path", "")))
                full_path = self.path_utils.normalize_path(
                    f"{folder}/{rel_path.lstrip('/')}"
                )
                media_id = resolved_map.get(self.path_utils.path_identity(full_path))
                if media_id is not None:
                    item["media_id"] = media_id
                    item["status"] = "exists"
                else:
                    item["media_id"] = 0
                    item["status"] = "missing"
                resolved_items[index] = item

        return [item for item in resolved_items if item is not None]

    def mark_manual_items_stale(self, media_folder: str) -> list[str]:
        """Mark manual entries missing when a scan removed or replaced their media ID."""
        with self._lock:
            root_path = self.path_utils.normalize_path(media_folder)
            root = self.path_utils.path_identity(root_path)
            configs = [
                config
                for config in (getattr(self.settings_state, "media_configs", []) or [])
                if self.path_utils.path_identity(
                    self.path_utils.normalize_path(str(config.get("path", "")))
                )
                == root
            ]
            if not configs:
                raise ValueError(f"No configured media folder matches: {media_folder}")
            db_path = self.settings_state.get_db_path(configs[0])
            normalized_db_path = self.path_utils.normalize_path(db_path)
            if not Path(normalized_db_path).is_file():
                raise FileNotFoundError(
                    f"Media database does not exist: {normalized_db_path}"
                )

            with self._connect() as con:
                entries = con.execute(
                    f"""
                    SELECT m.filter_id, m.media_id, m.rel_path, m.status
                    FROM filter_manual_list AS m
                    WHERE {self._path_match_sql("m.media_folder")}
                    """,
                    (root,),
                ).fetchall()
            if not entries:
                return []

            expected_paths = [
                self.path_utils.normalize_path(f"{root_path}/{rel_path.lstrip('/')}")
                for _, _, rel_path, _ in entries
            ]
            with self.db_service.connect(normalized_db_path) as media_con:
                resolved_rows = media_con.execute(
                    f"""
                    SELECT id, file_path
                    FROM media_file
                    WHERE {self._path_list_match_sql("file_path")}
                    """,
                    (expected_paths,),
                ).fetchall()
            resolved = {
                self.path_utils.path_identity(
                    self.path_utils.normalize_path(file_path)
                ): int(media_id)
                for media_id, file_path in resolved_rows
            }

            stale_rows = [
                (int(filter_id), int(media_id))
                for filter_id, media_id, rel_path, status in entries
                if status != "missing"
                and resolved.get(
                    self.path_utils.path_identity(
                        self.path_utils.normalize_path(
                            f"{root_path}/{str(rel_path).lstrip('/')}"
                        )
                    )
                )
                != int(media_id)
            ]
            if not stale_rows:
                return []
            stale_filter_ids = sorted({filter_id for filter_id, _ in stale_rows})

            with self._connect() as con, transaction(con):
                for filter_id, media_id in stale_rows:
                    con.execute(
                        f"""
                        UPDATE filter_manual_list
                        SET status = 'missing'
                        WHERE filter_id = ? AND media_id = ?
                          AND {self._path_match_sql("media_folder")}
                        """,
                        (filter_id, media_id, root),
                    )
                rows = con.execute(
                    "SELECT name FROM media_filters "
                    "WHERE filter_id IN (SELECT unnest(?::BIGINT[]))",
                    (stale_filter_ids,),
                ).fetchall()
                names = [str(row[0]) for row in rows]
                con.execute(
                    """
                    UPDATE media_filters
                    SET needs_rebuild = TRUE
                    WHERE filter_id IN (SELECT unnest(?::BIGINT[]))
                    """,
                    (stale_filter_ids,),
                )
            return names
