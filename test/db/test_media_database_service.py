from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.media_database_service import MediaDatabaseService


def test_media_database_service_should_serialize_migrations_with_connections(
    tmp_path: Path,
) -> None:
    db_path = str(tmp_path / "media.db")
    db_service = MediaDatabaseService()
    migration_started = threading.Event()
    migration_finished = threading.Event()

    def run_migration() -> None:
        migration_started.set()
        DbMigrations(db_path, db_service=db_service).run_migrations()
        migration_finished.set()

    with ThreadPoolExecutor(max_workers=1) as executor:
        with db_service.connect(db_path) as connection:
            assert connection.execute("SELECT 1").fetchone() == (1,)
            migration = executor.submit(run_migration)
            assert migration_started.wait(timeout=5)
            assert not migration_finished.wait(timeout=0.1)

        migration.result(timeout=10)
        assert migration_finished.is_set()
