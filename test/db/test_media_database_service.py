from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep

import duckdb

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.db.filters.db_filters import DbFilters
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


def test_media_database_access_should_wait_for_scan_database_lock(
    tmp_path: Path,
) -> None:
    media_root = tmp_path / "media"
    media_root.mkdir()
    video_path = media_root / "film.mkv"
    video_path.touch()
    db_path = tmp_path / "media.db"
    DbMigrations(str(db_path)).run_migrations()
    with duckdb.connect(str(db_path)) as connection:
        connection.execute(
            "INSERT INTO media_file (id, media_path, file_path, user_tags) "
            "VALUES (?, ?, ?, ?)",
            (
                SnowflakeIdGenerator().generate(),
                media_root.as_posix(),
                video_path.as_posix(),
                ["Favorite"],
            ),
        )

    class SettingsState:
        media_configs = [{"path": media_root.as_posix()}]

        def get_db_path(self, _config: dict) -> str:
            return str(db_path)

        def set_tags(self, _tags: list[dict[str, str]]) -> None:
            pass

    settings = SettingsState()
    scanner = DbScanUtil(str(db_path))
    tags = DbTags(settings, tmp_path / "tag_catalog.db")
    history = DbPlayHistory(settings)
    db_filter = DbFilter(settings)
    filters = DbFilters(settings, tmp_path / "filter_catalog.db")
    service = MediaDatabaseService()

    operations = [
        lambda: scanner.get_media_file_paths(media_root.as_posix()),
        lambda: tags.get_tags(video_path.as_posix()),
        lambda: history.get_history(video_path.as_posix()),
        lambda: db_filter.count_filtered_media_folders([]),
        lambda: filters.resolve_manual_items(
            [
                {
                    "media_folder": media_root.as_posix(),
                    "media_id": 0,
                    "rel_path": video_path.name,
                    "status": "missing",
                }
            ]
        ),
    ]
    started = [threading.Event() for _ in operations]

    def run_operation(index: int, operation) -> None:
        started[index].set()
        operation()

    with ThreadPoolExecutor(max_workers=len(operations)) as executor:
        with service.lock(str(db_path)):
            futures = [
                executor.submit(run_operation, index, operation)
                for index, operation in enumerate(operations)
            ]
            assert all(event.wait(timeout=5) for event in started)
            sleep(0.2)
            assert not any(future.done() for future in futures)
        for future in futures:
            future.result(timeout=10)
