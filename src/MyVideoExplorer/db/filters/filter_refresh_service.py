from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.db.filters.filter_manual_order_store import FilterManualOrderStore
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.utils.filesystem.file_util import FileUtils

logger = logging.getLogger(__name__)


class FilterRefreshService:
    """Refresh cached filter counts and reconcile manual video ordering."""

    def __init__(
        self,
        db_path: Path,
        path_utils: FileUtils,
        db_filter: DbFilter,
        manual_order: FilterManualOrderStore,
        lock: threading.Lock,
    ) -> None:
        self.db_path = db_path
        self.path_utils = path_utils
        self.db_filter = db_filter
        self.manual_order = manual_order
        self._lock = lock

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(self.path_utils.normalize_path(self.db_path))

    def refresh_filter(
        self,
        name: str,
        cancellation: QueryCancellation | None = None,
    ) -> dict[str, Any]:
        """Refresh counts and reconcile manual filter items atomically."""
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        with self._lock:
            with self._connect() as con:
                row = con.execute(
                    "SELECT mf.filter_id, mf.name, mf.criteria, mf.folder_counts, "
                    "mf.total_count, mf.sort_option, mf.needs_rebuild, mf.group_id, "
                    "mf.is_system, mf.is_visible, mf.last_modified, fg.name "
                    "FROM media_filters mf "
                    "LEFT JOIN filter_groups fg ON fg.group_id = mf.group_id "
                    "WHERE mf.name = ?",
                    (name,),
                ).fetchone()
                if row is None:
                    raise KeyError(f"Saved filter does not exist: {name}")

                snapshot = {
                    "filter_id": int(row[0]),
                    "name": row[1],
                    "criteria": json.loads(row[2]),
                    "sort_option": row[5],
                    "needs_rebuild": bool(row[6]),
                    "group_id": row[7],
                    "group_name": row[11],
                    "is_system": bool(row[8]),
                    "is_visible": bool(row[9]),
                    "last_modified": row[10],
                }
                filter_id = snapshot["filter_id"]
                filters_criteria = snapshot["criteria"]
                sort_option = snapshot["sort_option"]

                existing_manual: list[dict[str, Any]] | None = None
                if sort_option == "manual":
                    mrows = con.execute(
                        """
                        SELECT media_folder, media_id, rel_path, status
                        FROM filter_manual_list
                        WHERE filter_id = ?
                        ORDER BY order_index
                        """,
                        (filter_id,),
                    ).fetchall()
                    existing_manual = [
                        {
                            "media_folder": mf,
                            "media_id": int(mid),
                            "rel_path": rp,
                            "status": st,
                        }
                        for mf, mid, rp, st in mrows
                    ]

        self.db_filter.validate_media_databases(filters_criteria)
        if cancellation is None:
            counts = self.db_filter.count_filtered_media_folders(filters_criteria)
        else:
            counts = self.db_filter.count_filtered_media_folders(
                filters_criteria,
                cancellation=cancellation,
            )
        manual_items: list[dict[str, Any]] | None = None
        if sort_option == "manual":
            if cancellation is None:
                matches = self.db_filter.matching_videos(filters_criteria)
            else:
                matches = self.db_filter.matching_videos(
                    filters_criteria,
                    cancellation=cancellation,
                )
            match_by_identity = {
                (
                    self.path_utils.path_identity(item["media_folder"]),
                    int(item["media_id"]),
                ): item
                for item in matches
            }
            manual_items = []
            seen: set[tuple[str, int]] = set()
            for item in existing_manual or []:
                identity = (
                    self.path_utils.path_identity(item["media_folder"]),
                    int(item["media_id"]),
                )
                match = match_by_identity.get(identity)
                if match is None or match["rel_path"] != item["rel_path"]:
                    continue
                manual_items.append(match)
                seen.add(identity)
            for match in matches:
                identity = (
                    self.path_utils.path_identity(match["media_folder"]),
                    int(match["media_id"]),
                )
                if identity not in seen:
                    manual_items.append(match)
                    seen.add(identity)

        keys = list(counts)
        values = [counts[key] for key in keys]
        total = sum(values)
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        with self._lock:
            with self._connect() as con:
                con.begin()
                try:
                    current = con.execute(
                        "SELECT name, criteria, sort_option, needs_rebuild, "
                        "last_modified FROM media_filters WHERE filter_id = ?",
                        (filter_id,),
                    ).fetchone()
                    if current is None:
                        raise RuntimeError(
                            f"Saved filter changed during refresh: {name}"
                        )
                    if (
                        current[0] != snapshot["name"]
                        or json.loads(current[1]) != filters_criteria
                        or current[2] != sort_option
                        or bool(current[3]) != snapshot["needs_rebuild"]
                        or current[4] != snapshot["last_modified"]
                    ):
                        raise RuntimeError(
                            f"Saved filter changed during refresh: {name}"
                        )

                    if manual_items is not None:
                        current_manual_rows = con.execute(
                            """
                            SELECT media_folder, media_id, rel_path, status
                            FROM filter_manual_list
                            WHERE filter_id = ?
                            ORDER BY order_index
                            """,
                            (filter_id,),
                        ).fetchall()
                        current_manual = [
                            {
                                "media_folder": media_folder,
                                "media_id": int(media_id),
                                "rel_path": rel_path,
                                "status": status,
                            }
                            for media_folder, media_id, rel_path, status in current_manual_rows
                        ]
                        if current_manual != existing_manual:
                            raise RuntimeError(
                                f"Saved filter changed during refresh: {name}"
                            )

                    con.execute(
                        """
                        UPDATE media_filters
                        SET folder_counts = map(?::VARCHAR[], ?::BIGINT[]),
                            total_count = ?,
                            needs_rebuild = CASE
                                WHEN sort_option = 'manual' THEN FALSE
                                ELSE needs_rebuild
                            END
                        WHERE filter_id = ?
                        """,
                        (keys, values, total, filter_id),
                    )
                    if manual_items is not None:
                        self.manual_order.replace_manual_list(
                            con, filter_id, manual_items
                        )
                    con.commit()
                except Exception:
                    con.rollback()
                    raise

        logger.debug("Refreshed saved filter %s: %s media folders", name, total)
        folder_counts = dict(counts)
        return {
            "name": name,
            "filters": filters_criteria,
            "folder_counts": folder_counts,
            "total_count": total,
            "sort_option": sort_option,
            "needs_rebuild": (
                False if sort_option == "manual" else snapshot["needs_rebuild"]
            ),
            "group_id": snapshot["group_id"],
            "group_name": snapshot["group_name"],
            "is_system": snapshot["is_system"],
            "is_visible": snapshot["is_visible"],
            "last_modified": snapshot["last_modified"],
        }
