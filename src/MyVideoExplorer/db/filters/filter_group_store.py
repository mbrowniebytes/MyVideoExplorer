from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class FilterGroupStore:
    """Persist filter groups and their saved-filter assignments."""

    def __init__(self, db_path: Path, path_utils: FileUtils) -> None:
        self.db_path = db_path
        self.path_utils = path_utils

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(self.path_utils.normalize_path(self.db_path))

    def list_groups(self) -> list[dict[str, Any]]:
        """Return all filter groups with their filter counts."""
        with self._connect() as con:
            rows = con.execute(
                "SELECT fg.group_id, fg.name, fg.is_system, "
                "COUNT(mf.filter_id) AS filter_count "
                "FROM filter_groups fg "
                "LEFT JOIN media_filters mf ON mf.group_id = fg.group_id "
                "GROUP BY fg.group_id, fg.name, fg.is_system "
                "ORDER BY fg.is_system DESC, lower(fg.name)"
            ).fetchall()
        return [
            {
                "group_id": row[0],
                "name": row[1],
                "is_system": bool(row[2]),
                "filter_count": int(row[3]),
            }
            for row in rows
        ]

    def create_group(self, name: str) -> int:
        """Create a user-defined filter group and return its group_id."""
        name = name.strip()
        if not name:
            raise ValueError("Group name cannot be empty.")
        with self._connect() as con, transaction(con):
            existing = con.execute(
                "SELECT group_id FROM filter_groups WHERE lower(name) = lower(?)",
                (name,),
            ).fetchone()
            if existing is not None:
                raise ValueError(
                    f"A filter group with the name '{name}' already exists. "
                    "Group names must be unique (case-insensitive)."
                )
            group_id = SnowflakeIdGenerator().generate()
            con.execute(
                "INSERT INTO filter_groups (group_id, name, is_system) "
                "VALUES (?, ?, FALSE)",
                (group_id, name),
            )
            return int(group_id)

    def mark_group_as_system(self, group_id: int) -> None:
        """Mark an existing filter group as system-owned."""
        with self._connect() as con, transaction(con):
            exists = con.execute(
                "SELECT 1 FROM filter_groups WHERE group_id = ?",
                (group_id,),
            ).fetchone()
            if exists is None:
                raise KeyError(f"Filter group not found: {group_id}")
            con.execute(
                "UPDATE filter_groups SET is_system = TRUE WHERE group_id = ?",
                (group_id,),
            )

    def rename_group(self, group_id: int, new_name: str) -> None:
        """Rename a filter group, rejecting system groups and duplicate names."""
        new_name = new_name.strip()
        if not new_name:
            raise ValueError("Group name cannot be empty.")
        with self._connect() as con, transaction(con):
            group = con.execute(
                "SELECT name, is_system FROM filter_groups WHERE group_id = ?",
                (group_id,),
            ).fetchone()
            if group is None:
                raise KeyError(f"Filter group not found: {group_id}")
            if group[1]:
                raise ValueError("System filter groups cannot be renamed.")
            existing = con.execute(
                "SELECT group_id FROM filter_groups "
                "WHERE lower(name) = lower(?) AND group_id != ?",
                (new_name, group_id),
            ).fetchone()
            if existing is not None:
                raise ValueError(
                    f"A filter group with the name '{new_name}' already exists."
                )
            con.execute(
                "UPDATE filter_groups SET name = ? WHERE group_id = ?",
                (new_name, group_id),
            )

    def delete_group(self, group_id: int) -> None:
        """Delete a user-created filter group and ungroup its filters."""
        with self._connect() as con, transaction(con):
            group = con.execute(
                "SELECT is_system FROM filter_groups WHERE group_id = ?",
                (group_id,),
            ).fetchone()
            if group is None:
                raise KeyError(f"Filter group not found: {group_id}")
            if group[0]:
                raise ValueError("System filter groups cannot be deleted.")
            con.execute(
                "UPDATE media_filters SET group_id = NULL WHERE group_id = ?",
                (group_id,),
            )
            con.execute(
                "DELETE FROM filter_groups WHERE group_id = ?",
                (group_id,),
            )

    def set_filter_group(self, name: str, group_id: int | None) -> None:
        """Update the group assignment for a saved filter."""
        with self._connect() as con:
            con.execute(
                "UPDATE media_filters SET group_id = ?, last_modified = now() "
                "WHERE name = ?",
                (group_id, name),
            )
