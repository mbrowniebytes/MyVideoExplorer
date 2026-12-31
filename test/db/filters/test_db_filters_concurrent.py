from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

import duckdb

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.filters.db_filters import DbFilters


def _setup_media_db(path: Path, media_id: int = 1) -> None:
    """Create a media database with a single video file."""
    DbMigrations(str(path)).run_migrations()
    file_path = str(path.parent / f"movie_{media_id}.mkv")
    with duckdb.connect(path.as_posix()) as con:
        con.execute(
            "INSERT INTO media_file (id, media_path, file_path, type, title) "
            "VALUES (?, ?, ?, 'video', 'Movie')",
            (media_id, file_path, file_path),
        )


def test_concurrent_mark_manual_items_stale_should_not_raise_connection_error(
    tmp_path: Path,
) -> None:
    """Multiple threads calling mark_manual_items_stale should not raise DuckDB errors.

    Regression test for the threading lock added to DbFilters to serialize
    concurrent access to filter_catalog.db.
    """
    # Create two isolated media databases
    media_dir_1 = tmp_path / "media1"
    media_dir_1.mkdir()
    media_db_1 = tmp_path / "media1.db"
    _setup_media_db(media_db_1, media_id=1)

    media_dir_2 = tmp_path / "media2"
    media_dir_2.mkdir()
    media_db_2 = tmp_path / "media2.db"
    _setup_media_db(media_db_2, media_id=2)

    # Build a settings state mock with two media configs
    state = MagicMock()
    state.media_configs = [
        {"path": str(media_dir_1)},
        {"path": str(media_dir_2)},
    ]

    def get_db_path(config: dict[str, str]) -> str:
        p = config.get("path", "")
        if str(media_dir_1) in p:
            return media_db_1.as_posix()
        return media_db_2.as_posix()

    state.get_db_path.side_effect = get_db_path

    # Create the filter store
    filter_db = tmp_path / "filter_catalog.db"
    store = DbFilters(state, db_path=filter_db)

    # Create a saved filter and insert manual entries for both media folders
    store.save_filter("TestFilter", [])

    # Query the filter_id directly from the database
    with store._connect() as con:
        row = con.execute(
            "SELECT filter_id FROM media_filters WHERE name = ?", ("TestFilter",)
        ).fetchone()
    assert row is not None
    filter_id = int(row[0])

    with store._connect() as con:
        con.execute(
            "INSERT INTO filter_manual_list "
            "(filter_id, order_index, media_folder, media_id, rel_path, status) "
            "VALUES (?, 1, ?, 1, 'movie_1.mkv', 'exists')",
            (filter_id, media_dir_1.as_posix()),
        )
        con.execute(
            "INSERT INTO filter_manual_list "
            "(filter_id, order_index, media_folder, media_id, rel_path, status) "
            "VALUES (?, 2, ?, 2, 'movie_2.mkv', 'exists')",
            (filter_id, media_dir_2.as_posix()),
        )

    errors: list[BaseException] = []
    results: list[list[str]] = []

    def call_stale(media_folder: str) -> None:
        try:
            result = store.mark_manual_items_stale(media_folder)
            results.append(result)
        except Exception as exc:  # noqa: BLE001 - concurrency test collects all errors
            errors.append(exc)

    threads = [
        threading.Thread(target=call_stale, args=(str(media_dir_1),)),
        threading.Thread(target=call_stale, args=(str(media_dir_2),)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    # No DuckDB connection errors should occur
    for err in errors:
        assert not isinstance(err, (duckdb.CatalogException, duckdb.IOException)), (
            f"Unexpected DuckDB error: {err}"
        )
    assert not errors, f"Concurrent calls raised errors: {errors}"
    assert len(results) == 2
