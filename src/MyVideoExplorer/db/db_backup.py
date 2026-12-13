from __future__ import annotations

import datetime as dt
import logging
import uuid
from pathlib import Path

import duckdb

_logger = logging.getLogger(__name__)


def backup_database(db_path: str) -> None:
    """Create a daily backup of a DuckDB database before mutations.

    Backups are stored in a ``backups/`` subdirectory next to the database,
    named ``{stem}_{YYYY-MM-DD}.db``.  Only one backup per day is kept, and
    at most 5 of the most recent backups are retained.
    """
    if not Path(db_path).exists():
        return

    db_path_obj = Path(db_path)
    backup_dir = db_path_obj.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    today_str = dt.datetime.now(dt.UTC).astimezone().strftime("%Y-%m-%d")
    backup_name = f"{db_path_obj.stem}_{today_str}{db_path_obj.suffix}"
    backup_path = backup_dir / backup_name

    # Only create one backup per day
    has_valid_backup = False
    if backup_path.exists():
        try:
            _validate_backup(backup_path)
            has_valid_backup = True
        except duckdb.Error, OSError:
            # Corrupt or unreadable backup - fall through and recreate it
            _logger.warning("Existing backup %s is invalid; recreating", backup_path)

    if not has_valid_backup:
        temporary_path = backup_dir / f".{backup_name}.{uuid.uuid4().hex}.tmp"
        try:
            target_path = temporary_path.resolve().as_posix().replace("'", "''")
            with duckdb.connect(str(db_path_obj)) as con:
                source_database_row = con.execute(
                    "SELECT current_database()"
                ).fetchone()
                if source_database_row is None:
                    raise RuntimeError("DuckDB did not report the source database.")
                source_database = source_database_row[0]
                source_database = source_database.replace('"', '""')
                con.execute(f"ATTACH '{target_path}' AS backup_target")
                con.execute(f'COPY FROM DATABASE "{source_database}" TO backup_target')
                con.execute("DETACH backup_target")

            with duckdb.connect(str(temporary_path), read_only=True) as con:
                con.execute("SELECT COUNT(*) FROM information_schema.tables").fetchone()
            temporary_path.replace(backup_path)
        except Exception:
            temporary_path.unlink(missing_ok=True)
            Path(f"{temporary_path}.wal").unlink(missing_ok=True)
            raise

    # Keep 5 most recent backups
    backup_pattern = f"{db_path_obj.stem}_*{db_path_obj.suffix}"
    backups = sorted(
        backup_dir.glob(backup_pattern),
        reverse=True,
        key=lambda p: p.stat().st_mtime,
    )

    max_backups = 5
    for old_backup in backups[max_backups:]:
        try:
            old_backup.unlink()
        except OSError:
            pass


def _validate_backup(backup_path: Path) -> None:
    with duckdb.connect(str(backup_path), read_only=True) as con:
        con.execute("SELECT COUNT(*) FROM information_schema.tables").fetchone()
