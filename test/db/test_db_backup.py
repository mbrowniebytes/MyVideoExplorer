from __future__ import annotations

import os

import duckdb
import pytest

from MyVideoExplorer.db.db_backup import backup_database


def test_backup_active_database_should_include_committed_writes(tmp_path):
    db_path = tmp_path / "active.duckdb"
    with duckdb.connect(str(db_path)) as connection:
        connection.execute("CREATE TABLE records (value INTEGER)")
        connection.execute("INSERT INTO records VALUES (42)")
        connection.commit()

        backup_database(str(db_path))

        backup_path = next((tmp_path / "backups").glob("active_*.duckdb"))
        with duckdb.connect(str(backup_path), read_only=True) as backup:
            assert backup.execute("SELECT value FROM records").fetchall() == [(42,)]


def test_backup_failure_should_be_reported_without_rotating_existing_backups(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "catalog.duckdb"
    with duckdb.connect(str(db_path)) as connection:
        connection.execute("CREATE TABLE records (value INTEGER)")

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    existing_backups = [
        backup_dir / f"catalog_2026-10-{day:02d}.duckdb" for day in range(1, 7)
    ]
    for path in existing_backups:
        path.write_text("existing backup", encoding="utf-8")

    def fail_connect(*_args, **_kwargs):
        raise RuntimeError("snapshot failed")

    monkeypatch.setattr(duckdb, "connect", fail_connect)

    with pytest.raises(RuntimeError, match="snapshot failed"):
        backup_database(str(db_path))

    assert all(path.exists() for path in existing_backups)
    assert not list(backup_dir.glob("*.tmp"))


def test_backup_success_should_retain_only_five_most_recent_backups(tmp_path):
    db_path = tmp_path / "catalog.duckdb"
    with duckdb.connect(str(db_path)) as connection:
        connection.execute("CREATE TABLE records (value INTEGER)")

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    existing_backups = [
        backup_dir / f"catalog_2026-10-{day:02d}.duckdb" for day in range(1, 7)
    ]
    for index, path in enumerate(existing_backups):
        path.write_text("existing backup", encoding="utf-8")
        timestamp = 1_600_000_000 + index
        os.utime(path, (timestamp, timestamp))

    backup_database(str(db_path))

    retained_backups = list(backup_dir.glob("catalog_*.duckdb"))
    assert len(retained_backups) == 5
    assert all(path.exists() for path in existing_backups[2:])
    assert not any(path.exists() for path in existing_backups[:2])
