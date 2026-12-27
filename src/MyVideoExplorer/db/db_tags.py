from __future__ import annotations

import json
import os
import threading
import weakref
from pathlib import Path
from typing import Any

import duckdb

from MyVideoExplorer.db.db_backup import backup_database
from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.db_transaction import transaction
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.utils.filesystem.file_util import FileUtils

DEFAULT_TAG_DB_PATH = Path("db") / "tag_catalog.db"


class DbTags:
    # Per-database-path locks, kept bounded by discarding entries whose lock is
    # no longer referenced outside the registry (weakref finalize callback).
    _tag_update_locks: dict[str, weakref.ReferenceType[threading.RLock]] = {}
    _tag_update_locks_guard = threading.Lock()

    def __init__(
        self,
        settings_state: Any,
        db_path: Path | str = DEFAULT_TAG_DB_PATH,
        path_utils: FileUtils | None = None,
        cancellation: QueryCancellation | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        self.settings_state = settings_state
        self.cancellation = cancellation
        self.path_utils = path_utils or FileUtils()
        self.db_service = db_service
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._tags_cache: list[dict[str, str]] | None = None
        self._tag_counts_cache: dict[str, int] | None = None
        DbMigrations(str(self.db_path), db_type="tag_catalog").run_migrations()
        self._recover_pending_tag_update()
        self._sync_state()

    @staticmethod
    def _file_path_predicate() -> str:
        return "lower(file_path) = lower(?)" if os.name == "nt" else "file_path = ?"

    @staticmethod
    def _file_path_parameters(file_path: str) -> tuple[str, ...]:
        return (file_path,)

    def list_tags(self) -> list[dict[str, str]]:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            if self._tags_cache is not None:
                return [dict(item) for item in self._tags_cache]
            with duckdb.connect(
                self.path_utils.normalize_path(self.db_path), read_only=True
            ) as con:
                rows = con.execute(
                    "SELECT tag, color FROM tags ORDER BY lower(tag)"
                ).fetchall()
            self._tags_cache = [{"tag": row[0], "color": row[1]} for row in rows]
            return [dict(item) for item in self._tags_cache]

    def add_catalog_tag(
        self, tag: str, color: str = "#808080", *, publish_state: bool = True
    ) -> bool:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            backup_database(str(self.db_path))
            normalized = self.settings_state.normalize_tags(
                [{"tag": tag, "color": color}]
            )
            if not normalized:
                return False
            tag_data = normalized[0]
            with duckdb.connect(self.path_utils.normalize_path(self.db_path)) as con:
                exists = con.execute(
                    "SELECT 1 FROM tags WHERE lower(tag) = lower(?)",
                    (tag_data["tag"],),
                ).fetchone()
                if exists:
                    return False
                con.execute(
                    "INSERT INTO tags (tag, color) VALUES (?, ?)",
                    (tag_data["tag"], tag_data["color"]),
                )
            self._tags_cache = None
            if publish_state:
                self._sync_state()
            return True

    def set_tag_color(
        self, tag: str, color: str, *, publish_state: bool = True
    ) -> bool:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            backup_database(str(self.db_path))
            normalized = self.settings_state.normalize_tags(
                [{"tag": tag, "color": color}]
            )
            if not normalized:
                return False
            with duckdb.connect(self.path_utils.normalize_path(self.db_path)) as con:
                updated = con.execute(
                    "UPDATE tags SET color = ? WHERE lower(tag) = lower(?) RETURNING tag",
                    (normalized[0]["color"], normalized[0]["tag"]),
                ).fetchone()
            if updated is None:
                return False
            self._tags_cache = None
            if publish_state:
                self._sync_state()
            return True

    def update_catalog_tag(
        self,
        old_tag: str,
        new_tag: str,
        color: str,
        *,
        publish_state: bool = True,
    ) -> bool:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            existing_tags = self.list_tags()
            matching = next(
                (
                    item
                    for item in existing_tags
                    if item["tag"].casefold() == old_tag.casefold()
                ),
                None,
            )
            if matching is None:
                return False
            if any(
                item["tag"].casefold() == new_tag.casefold()
                and item["tag"].casefold() != old_tag.casefold()
                for item in existing_tags
            ):
                return False

            updated_tags = [
                {
                    "tag": new_tag
                    if item["tag"].casefold() == old_tag.casefold()
                    else item["tag"],
                    "color": color
                    if item["tag"].casefold() == old_tag.casefold()
                    else item["color"],
                }
                for item in existing_tags
            ]
            self.replace_catalog(
                updated_tags,
                {old_tag: new_tag} if old_tag != new_tag else {},
                [],
                publish_state=publish_state,
            )
            return True

    def delete_catalog_tag(self, tag: str, *, publish_state: bool = True) -> bool:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            existing_tags = self.list_tags()
            matching = next(
                (
                    item
                    for item in existing_tags
                    if item["tag"].casefold() == tag.casefold()
                ),
                None,
            )
            if matching is None:
                return False
            remaining = [
                item
                for item in existing_tags
                if item["tag"].casefold() != tag.casefold()
            ]
            self.replace_catalog(
                remaining, {}, [matching["tag"]], publish_state=publish_state
            )
            return True

    def _check_cancelled(self) -> None:
        """Raise via the shared cancellation hook, when one is installed."""
        if self.cancellation is not None:
            self.cancellation.raise_if_cancelled()

    def replace_catalog(
        self,
        tags: list[dict[str, str]],
        renamed: dict[str, str],
        deleted: list[str],
        *,
        publish_state: bool = True,
    ) -> None:
        normalized = self.settings_state.normalize_tags(tags)
        if len(normalized) != len([tag for tag in tags if tag.get("tag", "").strip()]):
            raise ValueError("Tag names must be unique and colors must be valid.")

        with self._get_tag_update_lock():
            self._check_cancelled()
            self._recover_pending_tag_update_locked()
            media_db_paths = self._existing_media_db_paths()
            backup_database(self.path_utils.normalize_path(self.db_path))
            for db_path in media_db_paths:
                self._check_cancelled()
                backup_database(db_path)

            payload = {
                "tags": normalized,
                "renamed": renamed,
                "deleted": deleted,
                "media_db_paths": media_db_paths,
            }
            with (
                duckdb.connect(self.path_utils.normalize_path(self.db_path)) as con,
                transaction(con),
            ):
                con.execute(
                    "INSERT INTO tag_update_journal (operation_id, payload) "
                    "VALUES (?, ?)",
                    ["pending", json.dumps(payload)],
                )

            self._recover_pending_tag_update_locked()
            if publish_state:
                self._sync_state()

    def get_tags(self, file_path: str) -> list[str] | None:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            db_path = self._get_db_path(file_path)
            if (
                db_path is None
                or not Path(self.path_utils.normalize_path(db_path)).exists()
            ):
                return None

            DbMigrations(db_path).run_migrations()
            posix_path = self.path_utils.normalize_path(file_path)
            with duckdb.connect(self.path_utils.normalize_path(db_path)) as con:
                result = con.execute(
                    "SELECT user_tags FROM media_file "
                    f"WHERE {self._file_path_predicate()}",
                    self._file_path_parameters(posix_path),
                ).fetchone()

            return list(result[0] or []) if result is not None else None

    def set_tags(self, file_path: str, tags: list[str]) -> bool:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            db_path = self._get_db_path(file_path)
            if db_path is None:
                return False

            normalized_tags = self._normalize_user_tags(tags)
            DbMigrations(db_path).run_migrations()
            posix_path = self.path_utils.normalize_path(file_path)
            with duckdb.connect(self.path_utils.normalize_path(db_path)) as con:
                updated = con.execute(
                    "UPDATE media_file SET user_tags = ? "
                    f"WHERE {self._file_path_predicate()} "
                    "RETURNING file_path",
                    (normalized_tags, *self._file_path_parameters(posix_path)),
                ).fetchone()
                if updated is None:
                    config = self._get_matching_config(file_path)
                    media_path = (
                        self.path_utils.normalize_path(config.get("path", ""))
                        if config
                        else ""
                    )
                    row_id = SnowflakeIdGenerator().generate()
                    con.execute(
                        "INSERT INTO media_file "
                        "(id, media_path, file_path, user_tags) VALUES (?, ?, ?, ?)",
                        (row_id, media_path, posix_path, normalized_tags),
                    )
                    updated = (posix_path,)
            if updated is not None:
                self.invalidate_tag_counts()
                return True
            return False

    @staticmethod
    def _normalize_user_tags(tags: Any) -> list[str]:
        if tags is None:
            return []
        if isinstance(tags, str):
            values = [tags]
        elif isinstance(tags, (list, tuple, set)):
            values = tags
        else:
            values = [tags]

        normalized: list[str] = []
        for value in values:
            if value is None:
                continue
            tag = str(value).strip()
            if tag and tag not in normalized:
                normalized.append(tag)
        return normalized

    def invalidate_tag_counts(self) -> None:
        self._tag_counts_cache = None

    def get_tag_counts(self) -> dict[str, int]:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()
            if self._tag_counts_cache is not None:
                return dict(self._tag_counts_cache)
            counts: dict[str, int] = {}
            visited_paths: set[str] = set()
            for config in self.settings_state.media_configs:
                db_path = self.settings_state.get_db_path(config)
                resolved_db_path = self.path_utils.resolve_path(db_path)
                database_identity = self.path_utils.path_identity(resolved_db_path)
                if (
                    database_identity in visited_paths
                    or not Path(self.path_utils.normalize_path(db_path)).exists()
                ):
                    continue
                visited_paths.add(database_identity)

                DbMigrations(db_path, db_service=self.db_service).run_migrations()
                connection = (
                    self.db_service.connect(db_path)
                    if self.db_service is not None
                    else duckdb.connect(
                        self.path_utils.normalize_path(db_path), read_only=False
                    )
                )
                with connection as con:
                    rows = con.execute(
                        """
                        SELECT tag, count(*)
                        FROM media_file, unnest(user_tags) AS tags(tag)
                        GROUP BY tag
                        """
                    ).fetchall()
                for tag, quantity in rows:
                    key = tag.casefold()
                    counts[key] = counts.get(key, 0) + quantity
            self._tag_counts_cache = counts
            return dict(counts)

    def _update_media_assignments(
        self,
        renamed: dict[str, str],
        deleted: list[str],
        media_db_paths: list[str] | None = None,
    ) -> None:
        if not renamed and not deleted:
            return
        rename_map = {old.casefold(): new for old, new in renamed.items()}
        deleted_tags = {tag.casefold() for tag in deleted}
        database_paths = (
            self._existing_media_db_paths()
            if media_db_paths is None
            else media_db_paths
        )
        for db_path in database_paths:
            normalized_db_path = self.path_utils.normalize_path(db_path)
            self._check_cancelled()
            if not Path(normalized_db_path).exists():
                raise FileNotFoundError(
                    f"Cannot complete tag update; media database is missing: {db_path}"
                )
            DbMigrations(db_path, db_service=self.db_service).run_migrations()
            connection = (
                self.db_service.connect(db_path)
                if self.db_service is not None
                else duckdb.connect(normalized_db_path, read_only=False)
            )
            with connection as con, transaction(con):
                media_rows = con.execute(
                    "SELECT file_path, user_tags FROM media_file "
                    "WHERE user_tags IS NOT NULL"
                ).fetchall()
                updates: list[tuple[list[str], str]] = []
                for file_path, tags in media_rows:
                    updated: list[str] = []
                    seen: set[str] = set()
                    for tag in tags or []:
                        normalized_tag = rename_map.get(tag.casefold(), tag)
                        if normalized_tag.casefold() in deleted_tags:
                            continue
                        if normalized_tag.casefold() not in seen:
                            updated.append(normalized_tag)
                            seen.add(normalized_tag.casefold())
                    if updated != list(tags or []):
                        updates.append((updated, file_path))
                if updates:
                    con.executemany(
                        "UPDATE media_file SET user_tags = ? WHERE file_path = ?",
                        updates,
                    )
        self.invalidate_tag_counts()

    def _existing_media_db_paths(self) -> list[str]:
        database_paths: list[str] = []
        visited_paths = {
            self.path_utils.path_identity(
                self.path_utils.resolve_path(str(self.db_path))
            )
        }
        for config in self.settings_state.media_configs:
            db_path = self.settings_state.get_db_path(config)
            normalized_path = self.path_utils.normalize_path(db_path)
            database_identity = self.path_utils.path_identity(
                self.path_utils.resolve_path(db_path)
            )
            if database_identity in visited_paths:
                continue
            visited_paths.add(database_identity)
            if Path(normalized_path).exists():
                database_paths.append(normalized_path)
        return database_paths

    def _get_tag_update_lock(self) -> threading.RLock:
        resolved_path = self.path_utils.path_identity(
            self.path_utils.resolve_path(str(self.db_path))
        )
        locks = type(self)._tag_update_locks
        with type(self)._tag_update_locks_guard:
            reference = locks.get(resolved_path)
            lock = reference() if reference is not None else None
            if lock is None:
                lock = threading.RLock()

                def discard(
                    _reference: weakref.ReferenceType[threading.RLock],
                    _path: str = resolved_path,
                ) -> None:
                    with type(self)._tag_update_locks_guard:
                        if locks.get(_path) is _reference:
                            del locks[_path]

                locks[resolved_path] = weakref.ref(lock, discard)
            return lock

    def _recover_pending_tag_update(self) -> None:
        with self._get_tag_update_lock():
            self._recover_pending_tag_update_locked()

    def _recover_pending_tag_update_locked(self) -> None:
        with duckdb.connect(self.path_utils.normalize_path(self.db_path)) as con:
            pending = con.execute(
                "SELECT payload FROM tag_update_journal WHERE operation_id = ?",
                ["pending"],
            ).fetchone()
        if pending is None:
            return

        self._check_cancelled()
        try:
            payload = json.loads(pending[0])
            tags = payload["tags"]
            renamed = payload["renamed"]
            deleted = payload["deleted"]
            media_db_paths = payload["media_db_paths"]
        except (json.JSONDecodeError, KeyError, TypeError) as ex:
            raise RuntimeError("The pending tag update record is invalid.") from ex

        self._update_media_assignments(renamed, deleted, media_db_paths)
        self._publish_tag_catalog(tags)

    def _publish_tag_catalog(self, tags: list[dict[str, str]]) -> None:
        with (
            duckdb.connect(self.path_utils.normalize_path(self.db_path)) as con,
            transaction(con),
        ):
            con.execute("DELETE FROM tags")
            if tags:
                con.executemany(
                    "INSERT INTO tags (tag, color) VALUES (?, ?)",
                    [(item["tag"], item["color"]) for item in tags],
                )
            con.execute(
                "DELETE FROM tag_update_journal WHERE operation_id = ?",
                ["pending"],
            )
        self._tags_cache = None
        self.invalidate_tag_counts()

    def _sync_state(self) -> None:
        self.settings_state.set_tags(self.list_tags())

    def _get_matching_config(self, file_path: str) -> dict[str, Any] | None:
        target_path = self.path_utils.normalize_path(file_path)
        matching_configs: list[tuple[int, dict[str, Any]]] = []
        for config in self.settings_state.media_configs:
            configured_path = str(config.get("path", ""))
            if not configured_path:
                continue
            root_path = self.path_utils.normalize_path(configured_path)
            if not self.path_utils.is_same_or_descendant(target_path, root_path):
                continue
            matching_configs.append((self.path_utils.depth(root_path), config))

        if not matching_configs:
            return None
        return max(matching_configs, key=lambda item: item[0])[1]

    def _get_db_path(self, file_path: str) -> str | None:
        config = self._get_matching_config(file_path)
        if config is None:
            return None
        return self.settings_state.get_db_path(config)
