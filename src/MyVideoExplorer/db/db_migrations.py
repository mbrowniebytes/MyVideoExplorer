from __future__ import annotations

import logging
import re
import threading
import weakref
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from typing import Literal

import duckdb

from MyVideoExplorer.db.db_backup import backup_database
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.utils.filesystem.file_util import FileUtils

_logger = logging.getLogger(__name__)

DbType = Literal["media", "filter_catalog", "tag_catalog"]
_SUPPORTED_DB_TYPES: frozenset[DbType] = frozenset(
    {"media", "filter_catalog", "tag_catalog"}
)


class DbMigrations:
    # Per-database-path locks, kept bounded by discarding entries whose lock is
    # no longer referenced outside the registry (weakref finalize callback).
    _migration_locks: dict[str, weakref.ReferenceType[threading.Lock]] = {}
    _migration_locks_guard = threading.Lock()

    def __init__(
        self,
        db_path: str,
        db_type: DbType = "media",
        db_service: MediaDatabaseService | None = None,
    ):
        if db_type not in _SUPPORTED_DB_TYPES:
            raise ValueError(f"Unsupported database type: {db_type}")
        self.db_path = FileUtils.normalize_path(db_path)
        self.db_type = db_type
        self.db_service = db_service or (
            MediaDatabaseService() if db_type == "media" else None
        )
        self.migrations_dir = Path(__file__).parent / "migrations"

    _HEADER_START_RE = re.compile(r"^--\s*@migration\s*$")
    _HEADER_FIELD_RE = re.compile(r"^--\s+(\w+):\s*(.*)$")

    @staticmethod
    def _parse_migration_header(migration_path: Path) -> dict[str, str]:
        """Parse the Liquibase-style multiline header from a migration SQL file.

        Expects a block like:
            -- @migration
            -- db: media
            -- purpose: Recreate media_file with BIGINT PK
            -- python_pre_step: reassign_snowflake_ids

        Returns required database and purpose fields, with an optional pre-step.
        """
        try:
            text = migration_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise ValueError(
                f"Unable to read migration metadata in '{migration_path.name}': {error}"
            ) from error

        lines = text.splitlines()
        if not lines or not DbMigrations._HEADER_START_RE.match(lines[0].strip()):
            raise ValueError(
                f"Invalid migration metadata in '{migration_path.name}': "
                "expected '-- @migration' on the first line."
            )

        header: dict[str, str] = {}
        for line in lines[1:]:
            stripped = line.strip()
            # Inside the header block: read consecutive -- lines
            if not stripped.startswith("--"):
                break  # end of comment block
            m = DbMigrations._HEADER_FIELD_RE.match(stripped)
            if m:
                key, value = m.group(1), m.group(2).strip()
                if key in header:
                    raise ValueError(
                        f"Invalid migration metadata in '{migration_path.name}': "
                        f"duplicate '{key}' field."
                    )
                header[key] = value
            elif stripped == "--":
                break
        database_type = header.get("db", "")
        if database_type not in _SUPPORTED_DB_TYPES:
            raise ValueError(
                f"Invalid migration metadata in '{migration_path.name}': "
                f"unsupported database type '{database_type}'."
            )
        if not header.get("purpose", "").strip():
            raise ValueError(
                f"Invalid migration metadata in '{migration_path.name}': "
                "a non-empty purpose field is required."
            )
        if "python_pre_step" in header and not header["python_pre_step"]:
            raise ValueError(
                f"Invalid migration metadata in '{migration_path.name}': "
                "python_pre_step cannot be empty."
            )
        return header

    def _is_migration_for_type(self, migration_path: Path) -> bool:
        header = self._parse_migration_header(migration_path)
        return header.get("db") == self.db_type

    @staticmethod
    def _get_python_pre_step(header: dict[str, str] | None) -> str | None:
        """Extract the python_pre_step name from a migration header, if present."""
        if header is None:
            return None
        return header.get("python_pre_step")

    def run_migrations(self) -> None:
        if not str(self.db_path).strip():
            raise ValueError("Database path is empty. A valid media name is required.")

        resolved_path = FileUtils.resolve_path(self.db_path)
        service_lock = (
            self.db_service.lock(self.db_path)
            if self.db_service is not None
            else nullcontext()
        )
        with service_lock, self._get_migration_lock(resolved_path):
            self._run_migrations_locked()

    @classmethod
    def _get_migration_lock(cls, resolved_path: str) -> threading.Lock:
        with cls._migration_locks_guard:
            reference = cls._migration_locks.get(resolved_path)
            lock = reference() if reference is not None else None
            if lock is None:
                lock = threading.Lock()

                def discard(
                    _reference: weakref.ReferenceType[threading.Lock],
                    _path: str = resolved_path,
                ) -> None:
                    with cls._migration_locks_guard:
                        if cls._migration_locks.get(_path) is _reference:
                            del cls._migration_locks[_path]

                cls._migration_locks[resolved_path] = weakref.ref(lock, discard)
            return lock

    def _run_migrations_locked(self) -> None:
        database_existed = Path(self.db_path).is_file()
        db_dir = Path(self.db_path).parent
        if db_dir != Path():
            db_dir.mkdir(parents=True, exist_ok=True)

        con = (
            self.db_service.open(self.db_path)
            if self.db_service is not None
            else duckdb.connect(self.db_path)
        )
        try:
            # Check if schema_migrations table exists
            table_exists = False
            try:
                res = con.execute(
                    "SELECT 1 FROM information_schema.tables WHERE table_name = 'schema_migrations'"
                ).fetchone()
                if res:
                    table_exists = True
            except duckdb.Error:
                # Table listing itself failed - treat as fresh/not-migrated DB
                _logger.debug(
                    "schema_migrations lookup failed; treating as absent",
                    exc_info=True,
                )

            applied = []
            if table_exists:
                applied = [
                    row[0]
                    for row in con.execute(
                        "SELECT version FROM schema_migrations"
                    ).fetchall()
                ]

            # Map python_pre_step names to bound methods
            pre_step_dispatch: dict[
                str, Callable[[duckdb.DuckDBPyConnection], None]
            ] = {
                "normalize_legacy_paths": self._normalize_legacy_paths,
                "reassign_snowflake_ids": self._reassign_to_snowflake_ids,
                "reassign_filter_to_snowflake_ids": self._reassign_filter_to_snowflake_ids,
            }
            pre_step_db_types: dict[str, DbType] = {
                "normalize_legacy_paths": "media",
                "reassign_snowflake_ids": "media",
                "reassign_filter_to_snowflake_ids": "filter_catalog",
            }

            # Validate every migration before selecting this database's files.
            migration_files: list[tuple[Path, dict[str, str]]] = []
            for path in sorted(self.migrations_dir.iterdir()):
                if path.suffix != ".sql":
                    continue
                header = self._parse_migration_header(path)
                pre_step_name = self._get_python_pre_step(header)
                if pre_step_name is not None:
                    if pre_step_name not in pre_step_dispatch:
                        raise ValueError(
                            f"Unknown python_pre_step '{pre_step_name}' "
                            f"in migration '{path.name}'."
                        )
                    expected_db_type = pre_step_db_types[pre_step_name]
                    if header["db"] != expected_db_type:
                        raise ValueError(
                            f"Invalid migration metadata in '{path.name}': "
                            f"python_pre_step '{pre_step_name}' requires "
                            f"database type '{expected_db_type}'."
                        )
                if header["db"] == self.db_type:
                    migration_files.append((path, header))

            pending_migrations = [
                (migration_path, header)
                for migration_path, header in migration_files
                if migration_path.name not in applied
            ]
            if database_existed and pending_migrations:
                backup_database(self.db_path)

            for migration_path, header in pending_migrations:
                migration_file = migration_path.name
                _logger.info(f"Applying migration: {migration_file}")
                pre_step_name = self._get_python_pre_step(header)
                with migration_path.open(encoding="utf-8") as f:
                    sql = f.read()
                con.begin()
                try:
                    if pre_step_name is not None:
                        pre_step_dispatch[pre_step_name](con)
                    con.execute(sql)
                    con.execute(
                        "INSERT INTO schema_migrations (version) VALUES (?)",
                        (migration_file,),
                    )
                    con.commit()
                except BaseException:
                    con.rollback()
                    raise
        finally:
            con.close()

    @staticmethod
    def _normalize_legacy_paths(con: duckdb.DuckDBPyConnection) -> None:
        """Normalize old separator styles while preserving rows that collide."""
        columns = [
            column[0]
            for column in con.execute("SELECT * FROM media_file LIMIT 0").description
        ]
        con.execute(
            "UPDATE media_file SET media_path = replace(media_path, chr(92), '/') "
            "WHERE media_path IS NOT NULL"
        )
        rows = [
            dict(zip(columns, row, strict=True))
            for row in con.execute("SELECT * FROM media_file").fetchall()
        ]
        groups: dict[str, list[dict]] = {}
        for row in rows:
            file_path = row.get("file_path")
            if file_path:
                key = FileUtils.normalize_path(file_path)
                groups.setdefault(key, []).append(row)

        array_columns = {"tags", "genres", "actors", "directors", "user_tags"}
        for normalized_path, grouped_rows in groups.items():
            winner = max(
                grouped_rows,
                key=lambda row: (
                    row["file_path"] == normalized_path,
                    -(row.get("id") or 0),
                ),
            )
            merged = dict(winner)
            for row in grouped_rows:
                if row is winner:
                    continue
                for column in columns:
                    value = row.get(column)
                    if column in {"id", "file_path"} or value is None:
                        continue
                    if column == "media_path":
                        if merged.get(column) is None:
                            merged[column] = FileUtils.normalize_path(value)
                        continue
                    if column in array_columns:
                        values = list(merged.get(column) or [])
                        for item in value or []:
                            if item not in values:
                                values.append(item)
                        merged[column] = values
                    elif column == "qty_played":
                        merged[column] = max(merged.get(column) or 0, value)
                    elif column in {"created_at", "modified_at", "last_played"}:
                        current = merged.get(column)
                        if (
                            current is None
                            or (column != "created_at" and value > current)
                            or (column == "created_at" and value < current)
                        ):
                            merged[column] = value
                    elif merged.get(column) is None:
                        merged[column] = value

            merged["file_path"] = normalized_path
            if merged.get("media_path"):
                merged["media_path"] = FileUtils.normalize_path(merged["media_path"])

            duplicate_ids = [
                row["id"] for row in grouped_rows if row["id"] != winner["id"]
            ]
            if duplicate_ids:
                con.execute(
                    "DELETE FROM media_file WHERE id IN (SELECT unnest(?))",
                    (duplicate_ids,),
                )

            update_columns = [column for column in columns if column != "id"]
            assignments = ", ".join(f'"{column}" = ?' for column in update_columns)
            con.execute(
                f"UPDATE media_file SET {assignments} WHERE id = ?",
                [merged.get(column) for column in update_columns] + [winner["id"]],
            )

        stats = con.execute(
            "SELECT media_path, subfolders_count, files_count, images_count, "
            "videos_count, nfo_count, other_count, last_scanned "
            "FROM media_path_stats"
        ).fetchall()
        stats_groups: dict[str, list[tuple]] = {}
        for row in stats:
            if row[0]:
                stats_groups.setdefault(FileUtils.normalize_path(row[0]), []).append(
                    row
                )
        for normalized_path, grouped_rows in stats_groups.items():
            winner = max(
                grouped_rows,
                key=lambda row: (row[7] is not None, row[7]),
            )
            con.execute(
                "DELETE FROM media_path_stats WHERE media_path IN (SELECT unnest(?))",
                ([row[0] for row in grouped_rows],),
            )
            con.execute(
                "INSERT INTO media_path_stats VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (normalized_path, *winner[1:]),
            )

    @staticmethod
    def _reassign_to_snowflake_ids(con: duckdb.DuckDBPyConnection) -> None:
        """Build an ID mapping table so the SQL migration can assign snowflake IDs.

        We cannot UPDATE the old INTEGER column with BIGINT snowflake values —
        the destination type overflows.  Instead we populate _id_mapping and let
        the SQL migration (20261101_snowflake_ids.sql) join against it when
        copying rows into the new BIGINT table.
        """
        con.execute(
            "CREATE TABLE IF NOT EXISTS _id_mapping "
            "(old_id BIGINT PRIMARY KEY, new_id BIGINT)"
        )
        con.execute("DELETE FROM _id_mapping")
        rows = con.execute("SELECT id FROM media_file WHERE id IS NOT NULL").fetchall()
        if not rows:
            return
        generator = SnowflakeIdGenerator()
        for (old_id,) in rows:
            new_id = generator.generate()
            con.execute(
                "INSERT INTO _id_mapping (old_id, new_id) VALUES (?, ?)",
                (old_id, new_id),
            )

    @staticmethod
    def _reassign_filter_to_snowflake_ids(con: duckdb.DuckDBPyConnection) -> None:
        """Reassign existing media_filters filter_id values to snowflake BIGINT IDs.

        This runs before the SQL migration that recreates the table with BIGINT PK,
        so the placeholder 0 values in the SQL are replaced with real snowflake IDs.
        """
        # Always create the mapping table so the SQL migration can reference it
        con.execute(
            "CREATE TABLE IF NOT EXISTS _filter_id_mapping "
            "(name TEXT PRIMARY KEY, new_id BIGINT)"
        )
        con.execute("DELETE FROM _filter_id_mapping")
        rows = con.execute("SELECT name FROM media_filters").fetchall()
        if not rows:
            return
        generator = SnowflakeIdGenerator()
        for (name,) in rows:
            new_id = generator.generate()
            con.execute(
                "INSERT INTO _filter_id_mapping (name, new_id) VALUES (?, ?)",
                (name, new_id),
            )
