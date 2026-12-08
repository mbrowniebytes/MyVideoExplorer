from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
from types import SimpleNamespace
from typing import cast

import duckdb
import pytest

from MyVideoExplorer.db.db_filters import DbFilters
from MyVideoExplorer.db.db_migrations import DbMigrations, DbType
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = PROJECT_ROOT / "src" / "MyVideoExplorer" / "db" / "migrations"


def test_run_migrations_on_fresh_install(tmp_path):
    db_path = tmp_path / "fresh_install.db"
    migration = DbMigrations(str(db_path))
    migration.migrations_dir = MIGRATIONS_DIR

    migration.run_migrations()

    assert db_path.exists()

    con = duckdb.connect(str(db_path))
    tables = {
        row[0]
        for row in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
    }

    assert {"schema_migrations", "media_file", "media_path_stats"}.issubset(tables)
    assert con.execute(
        "SELECT version FROM schema_migrations ORDER BY version"
    ).fetchall() == [
        ("20260801_create_media.sql",),
        ("20260803_add_play_history.sql",),
        ("20260930_add_user_tags.sql",),
        ("20261027_normalize_posix_paths.sql",),
        ("20261101_snowflake_ids.sql",),
        ("20261110_add_file_size.sql",),
        ("20261110_ffprobe_meta_tables.sql",),
        ("20261113_remove_ffprobe_foreign_keys.sql",),
        ("20261123_add_file_mtime_ns.sql",),
        ("20261207_ffprobe_scan_complete.sql",),
    ]
    columns = {
        row[0]
        for row in con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'media_file'"
        ).fetchall()
    }
    assert {"qty_played", "last_played", "user_tags", "file_mtime_ns"}.issubset(columns)
    con.close()
    assert not (tmp_path / "backups").exists()


def test_existing_database_with_pending_migration_should_be_backed_up_first(
    tmp_path,
):
    db_path = tmp_path / "existing.db"
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "CREATE TABLE schema_migrations "
            "(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)"
        )
        con.execute("CREATE TABLE records (value INTEGER)")
        con.execute("INSERT INTO records VALUES (42)")

    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990102_add_status.sql"
    (migrations_dir / migration_file).write_text(
        "-- @migration\n-- db: media\n-- purpose: Add a status column\n"
        "ALTER TABLE records ADD COLUMN status VARCHAR;\n",
        encoding="utf-8",
    )
    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir

    migration.run_migrations()

    backup_path = next((tmp_path / "backups").glob("existing_*.db"))
    with duckdb.connect(backup_path.as_posix(), read_only=True) as con:
        columns = {
            row[0]
            for row in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'records'"
            ).fetchall()
        }
        assert con.execute("SELECT value FROM records").fetchall() == [(42,)]
    assert columns == {"value"}

    with duckdb.connect(db_path.as_posix(), read_only=True) as con:
        columns = {
            row[0]
            for row in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'records'"
            ).fetchall()
        }
    assert columns == {"value", "status"}


def test_migration_pre_step_failure_should_roll_back_and_allow_retry(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "pre_step_failure.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990101_pre_step_failure.sql"
    (migrations_dir / migration_file).write_text(
        "-- @migration\n-- db: media\n-- purpose: Exercise pre-step rollback\n"
        "-- python_pre_step: normalize_legacy_paths\n"
        "INSERT INTO migration_marker VALUES (2);\n",
        encoding="utf-8",
    )
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "CREATE TABLE schema_migrations "
            "(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)"
        )
        con.execute("CREATE TABLE migration_marker (value INTEGER)")

    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir

    def failing_pre_step(con):
        con.execute("INSERT INTO migration_marker VALUES (1)")
        raise RuntimeError("injected pre-step failure")

    monkeypatch.setattr(migration, "_normalize_legacy_paths", failing_pre_step)
    with pytest.raises(RuntimeError, match="injected pre-step failure"):
        migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value FROM migration_marker").fetchall() == []
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == []

    monkeypatch.setattr(
        migration,
        "_normalize_legacy_paths",
        lambda con: con.execute("INSERT INTO migration_marker VALUES (1)"),
    )
    migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute(
            "SELECT value FROM migration_marker ORDER BY value"
        ).fetchall() == [(1,), (2,)]
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == [
            (migration_file,)
        ]


def test_migration_version_record_failure_should_roll_back_sql_and_allow_retry(
    tmp_path,
):
    db_path = tmp_path / "version_failure.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990101_version_failure.sql"
    (migrations_dir / migration_file).write_text(
        "-- @migration\n-- db: media\n-- purpose: Exercise version-record rollback\n"
        "INSERT INTO migration_marker VALUES (1);\n",
        encoding="utf-8",
    )
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "CREATE TABLE schema_migrations (version TEXT PRIMARY KEY "
            f"CHECK (version <> '{migration_file}'), "
            "applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)"
        )
        con.execute("CREATE TABLE migration_marker (value INTEGER)")

    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir
    with pytest.raises(duckdb.ConstraintException):
        migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value FROM migration_marker").fetchall() == []
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == []
        con.execute("DROP TABLE schema_migrations")
        con.execute(
            "CREATE TABLE schema_migrations "
            "(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)"
        )

    migration.run_migrations()
    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value FROM migration_marker").fetchall() == [(1,)]
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == [
            (migration_file,)
        ]


def test_migration_sql_failure_after_pre_step_should_roll_back_and_allow_retry(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "sql_failure.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990101_sql_failure.sql"
    migration_path = migrations_dir / migration_file
    migration_path.write_text(
        "-- @migration\n-- db: media\n-- purpose: Exercise SQL rollback after pre-step\n"
        "-- python_pre_step: normalize_legacy_paths\n"
        "INSERT INTO migration_marker VALUES (2);\n"
        "INSERT INTO missing_migration_table VALUES (3);\n",
        encoding="utf-8",
    )
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "CREATE TABLE schema_migrations "
            "(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)"
        )
        con.execute("CREATE TABLE migration_marker (value INTEGER)")

    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir
    monkeypatch.setattr(
        migration,
        "_normalize_legacy_paths",
        lambda con: con.execute("INSERT INTO migration_marker VALUES (1)"),
    )

    with pytest.raises(duckdb.CatalogException, match="missing_migration_table"):
        migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value FROM migration_marker").fetchall() == []
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == []

    migration_path.write_text(
        "-- @migration\n-- db: media\n-- purpose: Exercise SQL rollback after pre-step\n"
        "-- python_pre_step: normalize_legacy_paths\n"
        "INSERT INTO migration_marker VALUES (2);\n",
        encoding="utf-8",
    )
    migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute(
            "SELECT value FROM migration_marker ORDER BY value"
        ).fetchall() == [(1,), (2,)]
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == [
            (migration_file,)
        ]


def test_populated_ffprobe_migration_failure_should_preserve_data_and_allow_retry(
    tmp_path,
):
    db_path = tmp_path / "populated_ffprobe.db"
    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = MIGRATIONS_DIR
    migration.run_migrations()
    migration_file = "20261113_remove_ffprobe_foreign_keys.sql"
    original_sql = (MIGRATIONS_DIR / migration_file).read_text(encoding="utf-8")

    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "INSERT INTO media_file_video "
            "(id, media_file_id, stream_index, width, height, codec_name, bitrate) "
            "VALUES (101, 1, 0, 1920, 1080, 'h264', 5000000)"
        )
        con.execute(
            "INSERT INTO media_file_audio "
            "(id, media_file_id, stream_index, codec_name, channels, bitrate) "
            "VALUES (201, 1, 1, 'aac', 2, 192000)"
        )
        con.execute(
            "INSERT INTO media_file_subtitle "
            "(id, media_file_id, stream_index, format, lang, title) "
            "VALUES (301, 1, 2, 'subrip', 'en', 'English')"
        )
        con.execute(
            "DELETE FROM schema_migrations WHERE version = ?", (migration_file,)
        )

    migrations_dir = tmp_path / "retry_migrations"
    migrations_dir.mkdir()
    migration_path = migrations_dir / migration_file
    migration_path.write_text(
        original_sql + "\nINSERT INTO migration_failure_marker VALUES (1);\n",
        encoding="utf-8",
    )
    migration.migrations_dir = migrations_dir

    with pytest.raises(duckdb.CatalogException, match="migration_failure_marker"):
        migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute(
            "SELECT id, media_file_id, stream_index, width, height, codec_name, bitrate "
            "FROM media_file_video"
        ).fetchall() == [(101, 1, 0, 1920, 1080, "h264", 5000000)]
        assert con.execute(
            "SELECT id, media_file_id, stream_index, codec_name, channels, bitrate "
            "FROM media_file_audio"
        ).fetchall() == [(201, 1, 1, "aac", 2, 192000)]
        assert con.execute(
            "SELECT id, media_file_id, stream_index, format, lang, title "
            "FROM media_file_subtitle"
        ).fetchall() == [(301, 1, 2, "subrip", "en", "English")]
        assert (
            con.execute(
                "SELECT version FROM schema_migrations WHERE version = ?",
                (migration_file,),
            ).fetchall()
            == []
        )
        assert (
            con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_name LIKE '%_new'"
            ).fetchall()
            == []
        )

    migration_path.write_text(original_sql, encoding="utf-8")
    migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute(
            "SELECT id, media_file_id, stream_index, width, height, codec_name, bitrate "
            "FROM media_file_video"
        ).fetchall() == [(101, 1, 0, 1920, 1080, "h264", 5000000)]
        assert con.execute(
            "SELECT id, media_file_id, stream_index, codec_name, channels, bitrate "
            "FROM media_file_audio"
        ).fetchall() == [(201, 1, 1, "aac", 2, 192000)]
        assert con.execute(
            "SELECT id, media_file_id, stream_index, format, lang, title "
            "FROM media_file_subtitle"
        ).fetchall() == [(301, 1, 2, "subrip", "en", "English")]
        assert con.execute(
            "SELECT version FROM schema_migrations WHERE version = ?", (migration_file,)
        ).fetchall() == [(migration_file,)]
        assert (
            con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_name LIKE '%_new'"
            ).fetchall()
            == []
        )


def test_concurrent_first_migrations_should_run_once_per_database(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "concurrent_first_use.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990101_concurrent.sql"
    (migrations_dir / migration_file).write_text(
        "-- @migration\n-- db: media\n-- purpose: Exercise serialized first use\n"
        "-- python_pre_step: normalize_legacy_paths\n"
        "INSERT INTO migration_marker VALUES (1);\n",
        encoding="utf-8",
    )
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "CREATE TABLE schema_migrations "
            "(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)"
        )
        con.execute("CREATE TABLE migration_marker (value INTEGER)")

    first = DbMigrations(db_path.as_posix())
    second = DbMigrations(db_path.as_posix())
    first.migrations_dir = migrations_dir
    second.migrations_dir = migrations_dir
    first_in_pre_step = Event()
    second_started = Event()
    release_pre_step = Event()
    active_lock = Lock()
    active_pre_steps = 0
    overlapping_pre_steps = Event()

    def tracked_pre_step(con):
        nonlocal active_pre_steps
        with active_lock:
            active_pre_steps += 1
            if active_pre_steps > 1:
                overlapping_pre_steps.set()
        first_in_pre_step.set()
        if not release_pre_step.wait(timeout=5):
            raise TimeoutError("concurrent migration test did not release pre-step")
        with active_lock:
            active_pre_steps -= 1

    monkeypatch.setattr(first, "_normalize_legacy_paths", tracked_pre_step)
    monkeypatch.setattr(second, "_normalize_legacy_paths", tracked_pre_step)

    def run_second():
        second_started.set()
        second.run_migrations()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(first.run_migrations)
        assert first_in_pre_step.wait(timeout=5)
        second_future = executor.submit(run_second)
        assert second_started.wait(timeout=5)
        overlap_observed = overlapping_pre_steps.wait(timeout=0.5)
        release_pre_step.set()
        first_future.result(timeout=10)
        second_future.result(timeout=10)

    assert not overlap_observed
    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value FROM migration_marker").fetchall() == [(1,)]
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == [
            (migration_file,)
        ]


def test_replaced_older_database_at_same_path_should_run_missing_migrations(tmp_path):
    db_path = tmp_path / "replaceable.db"
    older_db_path = tmp_path / "older.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    first_migration = "20990101_create_base.sql"
    second_migration = "20990102_add_revision.sql"
    (migrations_dir / first_migration).write_text(
        "-- @migration\n-- db: media\n-- purpose: Create migration replacement fixture\n"
        "CREATE TABLE schema_migrations (version TEXT PRIMARY KEY);\n"
        "CREATE TABLE migration_data (value INTEGER);\n",
        encoding="utf-8",
    )
    (migrations_dir / second_migration).write_text(
        "-- @migration\n-- db: media\n-- purpose: Add a revision column\n"
        "ALTER TABLE migration_data ADD COLUMN revision INTEGER DEFAULT 1;\n",
        encoding="utf-8",
    )
    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir
    migration.run_migrations()

    with duckdb.connect(older_db_path.as_posix()) as con:
        con.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY)")
        con.execute("CREATE TABLE migration_data (value INTEGER)")
        con.execute("INSERT INTO schema_migrations VALUES (?)", (first_migration,))
        con.execute("INSERT INTO migration_data VALUES (7)")

    db_path.unlink()
    shutil.copy2(older_db_path, db_path)
    migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value, revision FROM migration_data").fetchall() == [
            (7, 1)
        ]
        assert con.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall() == [(first_migration,), (second_migration,)]


@pytest.mark.parametrize(
    "header",
    [
        "-- db: media\n-- purpose: Missing marker\n",
        "-- @migration\n-- purpose: Missing database type\n",
        "-- @migration\n-- db: media\n-- purpose:\n",
        "-- @migration\n-- db: unknown\n-- purpose: Unsupported database type\n",
    ],
)
def test_invalid_migration_metadata_should_fail_with_filename_and_preserve_database(
    tmp_path, header
):
    db_path = tmp_path / "invalid_metadata.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990103_invalid_metadata.sql"
    (migrations_dir / migration_file).write_text(
        f"{header}INSERT INTO migration_marker VALUES (1);\n", encoding="utf-8"
    )
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY)")
        con.execute("CREATE TABLE migration_marker (value INTEGER)")

    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir

    with pytest.raises(ValueError) as error:
        migration.run_migrations()

    assert migration_file in str(error.value)
    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value FROM migration_marker").fetchall() == []
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == []


def test_unknown_python_pre_step_should_fail_without_applying_migration(tmp_path):
    db_path = tmp_path / "unknown_pre_step.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990104_unknown_pre_step.sql"
    (migrations_dir / migration_file).write_text(
        "-- @migration\n-- db: media\n-- purpose: Unknown pre-step\n"
        "-- python_pre_step: missing_migration_helper\n"
        "INSERT INTO migration_marker VALUES (1);\n",
        encoding="utf-8",
    )
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY)")
        con.execute("CREATE TABLE migration_marker (value INTEGER)")

    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir

    with pytest.raises(ValueError) as error:
        migration.run_migrations()

    assert migration_file in str(error.value)
    assert "missing_migration_helper" in str(error.value)
    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT value FROM migration_marker").fetchall() == []
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == []


def test_migration_for_other_database_type_should_not_be_applied(tmp_path):
    db_path = tmp_path / "typed_migrations.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    migration_file = "20990105_filter_catalog.sql"
    (migrations_dir / migration_file).write_text(
        "-- @migration\n-- db: filter_catalog\n-- purpose: Create filter marker\n"
        "CREATE TABLE schema_migrations (version TEXT PRIMARY KEY);\n"
        "CREATE TABLE filter_marker (value INTEGER);\n",
        encoding="utf-8",
    )

    media_migration = DbMigrations(db_path.as_posix(), db_type="media")
    media_migration.migrations_dir = migrations_dir
    media_migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert (
            con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_name = 'filter_marker'"
            ).fetchone()
            is None
        )

    filter_migration = DbMigrations(db_path.as_posix(), db_type="filter_catalog")
    filter_migration.migrations_dir = migrations_dir
    filter_migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute("SELECT * FROM filter_marker").fetchall() == []
        assert con.execute("SELECT version FROM schema_migrations").fetchall() == [
            (migration_file,)
        ]


def test_migration_set_changes_should_be_seen_on_next_run(tmp_path):
    db_path = tmp_path / "changed_migration_set.db"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    first_migration = "20990106_create_migration_data.sql"
    (migrations_dir / first_migration).write_text(
        "-- @migration\n-- db: media\n-- purpose: Create migration data\n"
        "CREATE TABLE schema_migrations (version TEXT PRIMARY KEY);\n"
        "CREATE TABLE migration_data (value INTEGER);\n",
        encoding="utf-8",
    )
    migration = DbMigrations(db_path.as_posix())
    migration.migrations_dir = migrations_dir
    migration.run_migrations()

    second_migration = "20990107_add_revision.sql"
    (migrations_dir / second_migration).write_text(
        "-- @migration\n-- db: media\n-- purpose: Add revision\n"
        "ALTER TABLE migration_data ADD COLUMN revision INTEGER DEFAULT 1;\n",
        encoding="utf-8",
    )
    migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'migration_data' ORDER BY ordinal_position"
        ).fetchall() == [("value",), ("revision",)]
        assert con.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall() == [
            (first_migration,),
            (second_migration,),
        ]


def test_unknown_database_type_should_be_rejected(tmp_path):
    with pytest.raises(ValueError, match="Unsupported database type"):
        DbMigrations(
            (tmp_path / "unknown_type.db").as_posix(), db_type=cast(DbType, "unknown")
        )


def test_posix_path_migration_merges_colliding_legacy_rows(tmp_path):
    db_path = tmp_path / "legacy_paths.db"
    migration = DbMigrations(str(db_path))
    migration.migrations_dir = MIGRATIONS_DIR
    migration.run_migrations()

    with duckdb.connect(str(db_path)) as con:
        gen = SnowflakeIdGenerator()
        con.execute(
            "INSERT INTO media_file (id, media_path, file_path, title, user_tags, qty_played) "
            "VALUES (?, ?, ?, ?, ?, ?), (?, ?, ?, ?, ?, ?)",
            (
                gen.generate(),
                "\\media",
                "\\media\\film.mkv",
                "Legacy title",
                ["legacy"],
                7,
                gen.generate(),
                "/media",
                "/media/film.mkv",
                "POSIX title",
                ["posix"],
                3,
            ),
        )
        con.execute(
            "INSERT INTO media_path_stats (media_path, files_count, last_scanned) "
            "VALUES (?, ?, ?), (?, ?, ?)",
            (
                "\\media",
                1,
                "2024-01-01 00:00:00+00",
                "/media",
                2,
                "2025-01-01 00:00:00+00",
            ),
        )
        con.execute(
            "DELETE FROM schema_migrations WHERE version = ?",
            ("20261027_normalize_posix_paths.sql",),
        )

    migration.run_migrations()

    with duckdb.connect(str(db_path)) as con:
        media_rows = con.execute(
            "SELECT media_path, file_path, title, user_tags, qty_played FROM media_file"
        ).fetchall()
        stats_rows = con.execute(
            "SELECT media_path, files_count FROM media_path_stats"
        ).fetchall()
    assert media_rows == [
        ("/media", "/media/film.mkv", "POSIX title", ["posix", "legacy"], 7)
    ]
    assert stats_rows == [("/media", 2)]


def test_run_migrations_on_upgrade(tmp_path):
    db_path = tmp_path / "upgrade.db"
    con = duckdb.connect(str(db_path))
    con.execute(
        (MIGRATIONS_DIR / "20260801_create_media.sql").read_text(encoding="utf-8")
    )
    con.execute(
        "INSERT INTO schema_migrations (version) VALUES (?)",
        ("20260801_create_media.sql",),
    )
    con.close()

    migration_dir = tmp_path / "migrations"
    migration_dir.mkdir()
    shutil.copy2(
        MIGRATIONS_DIR / "20260801_create_media.sql",
        migration_dir / "20260801_create_media.sql",
    )
    shutil.copy2(
        MIGRATIONS_DIR / "20260803_add_play_history.sql",
        migration_dir / "20260803_add_play_history.sql",
    )
    shutil.copy2(
        MIGRATIONS_DIR / "20260930_add_user_tags.sql",
        migration_dir / "20260930_add_user_tags.sql",
    )
    (migration_dir / "20260802_add_upgrade_marker.sql").write_text(
        "-- @migration\n-- db: media\n-- purpose: Create upgrade marker table\n"
        "CREATE TABLE IF NOT EXISTS media_upgrade_marker (id INTEGER PRIMARY KEY);\n",
        encoding="utf-8",
    )

    migration = DbMigrations(str(db_path))
    migration.migrations_dir = migration_dir

    migration.run_migrations()

    con = duckdb.connect(str(db_path))
    applied_versions = con.execute(
        "SELECT version FROM schema_migrations ORDER BY version"
    ).fetchall()
    assert applied_versions == [
        ("20260801_create_media.sql",),
        ("20260802_add_upgrade_marker.sql",),
        ("20260803_add_play_history.sql",),
        ("20260930_add_user_tags.sql",),
    ]
    assert con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='media_upgrade_marker'"
    ).fetchone() == ("media_upgrade_marker",)
    con.close()


def test_snowflake_migration_converts_integer_ids(tmp_path):
    """Verify that the snowflake migration works when media_file.id is INTEGER.

    Older databases used INTEGER + SEQUENCE for auto-increment IDs.  The
    snowflake migration must convert these to BIGINT snowflake values without
    overflowing the INTEGER column during the transition.
    """
    db_path = tmp_path / "integer_ids.db"
    con = duckdb.connect(str(db_path))
    # Create the old-style schema with INTEGER + SEQUENCE
    con.execute("CREATE SEQUENCE media_id_seq START 1;")
    con.execute(
        "CREATE TABLE media_file ("
        "id INTEGER PRIMARY KEY DEFAULT nextval('media_id_seq'),"
        "media_path TEXT, file_path TEXT, type TEXT, title TEXT,"
        "year SMALLINT, plot TEXT, score DECIMAL(4,2), rated TEXT,"
        "runtime SMALLINT, tags VARCHAR[], genres VARCHAR[],"
        "actors VARCHAR[], directors VARCHAR[],"
        "qty_played INTEGER DEFAULT 0, last_played DATE,"
        "user_tags VARCHAR[] DEFAULT [],"
        "created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,"
        "modified_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP"
        ");"
    )
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_file_path ON media_file(file_path);"
    )
    con.execute(
        "CREATE TABLE media_path_stats ("
        "media_path TEXT PRIMARY KEY, subfolders_count INTEGER,"
        "files_count INTEGER, images_count INTEGER, videos_count INTEGER,"
        "nfo_count INTEGER, other_count INTEGER, last_scanned TIMESTAMPTZ"
        ");"
    )
    con.execute(
        "CREATE TABLE schema_migrations ("
        "version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP"
        ");"
    )
    # Mark earlier migrations as applied
    con.execute(
        "INSERT INTO schema_migrations (version) VALUES (?), (?), (?), (?)",
        (
            "20260801_create_media.sql",
            "20260803_add_play_history.sql",
            "20260930_add_user_tags.sql",
            "20261027_normalize_posix_paths.sql",
        ),
    )
    # Insert rows with auto-increment INTEGER IDs
    con.execute(
        "INSERT INTO media_file (media_path, file_path, title) VALUES "
        "('/test', '/test/a.mp4', 'Movie A'), "
        "('/test', '/test/b.mp4', 'Movie B'), "
        "('/test', '/test/c.mp4', 'Movie C')"
    )
    old_ids = [
        row[0]
        for row in con.execute("SELECT id FROM media_file ORDER BY id").fetchall()
    ]
    assert old_ids == [1, 2, 3], f"Expected [1, 2, 3], got {old_ids}"
    con.close()

    # Run migrations â€” the snowflake migration should convert INTEGER to BIGINT
    migration = DbMigrations(str(db_path))
    migration.migrations_dir = MIGRATIONS_DIR
    migration.run_migrations()

    # Verify the result
    con = duckdb.connect(str(db_path))
    col_type_row = con.execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name='media_file' AND column_name='id'"
    ).fetchone()
    assert col_type_row is not None and col_type_row[0] == "BIGINT", (
        f"Expected BIGINT, got {col_type_row}"
    )

    new_ids = [
        row[0]
        for row in con.execute("SELECT id FROM media_file ORDER BY id").fetchall()
    ]
    assert len(new_ids) == 3
    # All IDs should be snowflake values (> 1 trillion)
    for id_val in new_ids:
        assert id_val > 1_000_000_000_000, f"ID {id_val} is not a snowflake value"
    # IDs should be different from old sequential IDs
    assert new_ids != old_ids, "IDs were not converted to snowflake values"

    # Verify data integrity â€” titles should be preserved
    titles = [
        row[0]
        for row in con.execute("SELECT title FROM media_file ORDER BY id").fetchall()
    ]
    assert titles == ["Movie A", "Movie B", "Movie C"]

    # Verify the migration is recorded
    applied = [
        row[0]
        for row in con.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
    ]
    assert "20261101_snowflake_ids.sql" in applied

    # Verify _id_mapping cleanup table is gone
    mapping_exists = con.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_name='_id_mapping'"
    ).fetchone()
    assert mapping_exists is None, "_id_mapping table should be dropped after migration"

    con.close()


def _create_manual_filter_store(tmp_path: Path) -> DbFilters:
    media_db = tmp_path / "manual_media.db"
    DbMigrations(str(media_db)).run_migrations()
    with duckdb.connect(media_db.as_posix()) as con:
        con.executemany(
            """
            INSERT INTO media_file
                (id, media_path, file_path, type, title, qty_played)
            VALUES (?, '/media/a', ?, 'video', ?, ?)
            """,
            [
                (101, "/media/a/Group/Alpha.mp4", "Alpha", 2),
                (102, "/media/a/Group/Beta.mp4", "Beta", 9),
            ],
        )
    settings = SimpleNamespace(
        media_configs=[{"path": "/media/a", "db": media_db.as_posix()}],
        get_db_path=lambda config: config["db"],
    )
    return DbFilters(settings, tmp_path / "manual_filters.db")


def test_filter_catalog_upgrade_adds_manual_sort_fields(tmp_path):
    db_path = tmp_path / "existing_filters.db"
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "CREATE TABLE schema_migrations "
            "(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP)"
        )
        con.executemany(
            "INSERT INTO schema_migrations (version) VALUES (?)",
            [
                ("20261101_create_filter_catalog.sql",),
                ("20261102_filter_snowflake_ids.sql",),
            ],
        )
        con.execute(
            """
            CREATE TABLE media_filters (
                filter_id BIGINT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                criteria JSON NOT NULL,
                folder_counts MAP(VARCHAR, BIGINT) NOT NULL,
                total_count BIGINT,
                sort_order INTEGER NOT NULL
            )
            """
        )
        con.execute(
            """
            INSERT INTO media_filters
            VALUES (1, 'Existing', '[]'::JSON, map([]::VARCHAR[], []::BIGINT[]), NULL, 0)
            """
        )

    store = DbFilters(SimpleNamespace(media_configs=[]), db_path)

    result = store.get_filter("Existing")
    assert result is not None
    assert result["name"] == "Existing"
    assert result["filters"] == []
    assert result["folder_counts"] == {}
    assert result["total_count"] is None
    assert result["sort_option"] == "default"
    assert result["needs_rebuild"] is False
    assert result["is_system"] is False
    assert result["is_visible"] is True
    assert result["group_id"] is None


def test_manual_refresh_preserves_order_appends_matches_and_reindexes(tmp_path):
    store = _create_manual_filter_store(tmp_path)
    store.save_filter(
        "Playlist",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": "/media/a",
                "media_id": 102,
                "rel_path": "Group/Beta.mp4",
            }
        ],
    )

    store.refresh_filter("Playlist")

    assert [item["media_id"] for item in store.get_manual_items("Playlist")] == [
        102,
        101,
    ]
    with duckdb.connect(store.path_utils.normalize_path(store.db_path)) as con:
        assert con.execute(
            "SELECT order_index FROM filter_manual_list ORDER BY order_index"
        ).fetchall() == [(1,), (2,)]


def test_scan_marks_stale_items_without_relinking_and_refresh_removes_them(tmp_path):
    store = _create_manual_filter_store(tmp_path)
    store.save_filter(
        "Playlist",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": "/media/a",
                "media_id": 101,
                "rel_path": "Group/Alpha.mp4",
            }
        ],
    )
    media_db = store.settings_state.media_configs[0]["db"]
    with duckdb.connect(media_db) as con:
        con.execute("UPDATE media_file SET id = 103 WHERE id = 101")

    assert store.mark_manual_items_stale("/media/a") == ["Playlist"]
    assert store.get_manual_items("Playlist")[0]["status"] == "missing"
    stale_filter = store.get_filter("Playlist")
    assert stale_filter is not None
    assert stale_filter["needs_rebuild"] is True

    store.refresh_filter("Playlist")

    assert [
        (item["media_id"], item["status"])
        for item in store.get_manual_items("Playlist")
    ] == [
        (103, "exists"),
        (102, "exists"),
    ]
    refreshed_filter = store.get_filter("Playlist")
    assert refreshed_filter is not None
    assert refreshed_filter["needs_rebuild"] is False


def test_live_sort_and_nonmanual_refresh_do_not_rewrite_manual_rows(tmp_path):
    store = _create_manual_filter_store(tmp_path)
    results = store.db_filter.matching_videos([], sort_option="qty_played")
    assert [item["media_id"] for item in results] == [102, 101]

    store.save_filter(
        "Live",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": "/media/a",
                "media_id": 102,
                "rel_path": "Group/Beta.mp4",
            }
        ],
    )
    store.save_filter("Live", [], original_name="Live", sort_option="a_z")
    before = store.get_manual_items("Live")

    store.refresh_filter("Live")

    live_filter = store.get_filter("Live")
    assert live_filter is not None
    assert live_filter["sort_option"] == "a_z"
    assert store.get_manual_items("Live") == before


def test_metadata_sorts_use_title_ascending_as_tie_breaker(tmp_path):
    store = _create_manual_filter_store(tmp_path)
    media_db = store.settings_state.media_configs[0]["db"]
    with duckdb.connect(media_db) as con:
        con.execute(
            """
            UPDATE media_file
            SET title = CASE id WHEN 101 THEN 'Zulu' ELSE 'Aardvark' END,
                qty_played = 5,
                last_played = DATE '2026-11-03'
            """
        )

    for sort_option in ("last_played", "qty_played"):
        results = store.db_filter.matching_videos([], sort_option=sort_option)
        assert [item["title"] for item in results] == ["Aardvark", "Zulu"]


@pytest.fixture
def snowflake_clock_state(monkeypatch):
    monkeypatch.setattr(SnowflakeIdGenerator, "_last_timestamp", -1, raising=False)
    monkeypatch.setattr(SnowflakeIdGenerator, "_sequence", 0, raising=False)


def test_generate_across_instances_concurrently_should_return_unique_ids(
    monkeypatch, snowflake_clock_state
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))
    generators = [SnowflakeIdGenerator() for _ in range(32)]

    with ThreadPoolExecutor(max_workers=len(generators)) as executor:
        generated_ids = list(
            executor.map(lambda generator: generator.generate(), generators)
        )

    assert len(set(generated_ids)) == len(generated_ids)


def test_generate_across_subclasses_should_return_unique_ids(
    monkeypatch, snowflake_clock_state
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))

    class SpecializedGenerator(SnowflakeIdGenerator):
        pass

    generated_ids = [
        SnowflakeIdGenerator().generate(),
        SpecializedGenerator().generate(),
    ]

    assert len(set(generated_ids)) == len(generated_ids)


def test_generate_during_clock_rollback_should_remain_unique_and_monotonic(
    monkeypatch, snowflake_clock_state
):
    times = iter(
        [
            SnowflakeIdGenerator.EPOCH_MS + 1_000,
            SnowflakeIdGenerator.EPOCH_MS + 999,
            SnowflakeIdGenerator.EPOCH_MS + 1_000,
        ]
    )
    monkeypatch.setattr(
        SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: next(times))
    )
    generator = SnowflakeIdGenerator()

    generated_ids = [generator.generate() for _ in range(3)]

    assert generated_ids == sorted(generated_ids)
    assert len(set(generated_ids)) == len(generated_ids)


def test_generate_after_sequence_overflow_should_remain_unique(
    monkeypatch, snowflake_clock_state
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))
    generator = SnowflakeIdGenerator()

    generated_ids = [generator.generate() for _ in range(8_194)]

    assert len(set(generated_ids)) == len(generated_ids)
    assert generated_ids == sorted(generated_ids)


def test_generate_after_restart_with_forward_clock_should_remain_unique(
    monkeypatch, snowflake_clock_state
):
    first_time = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(
        SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: first_time)
    )
    previous_id = SnowflakeIdGenerator().generate()

    monkeypatch.setattr(SnowflakeIdGenerator, "_last_timestamp", -1)
    monkeypatch.setattr(SnowflakeIdGenerator, "_sequence", 0)
    monkeypatch.setattr(
        SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: first_time + 1)
    )

    next_id = SnowflakeIdGenerator().generate()

    assert next_id > previous_id


def test_ids_from_recreated_generators_should_insert_into_shared_database(
    monkeypatch, snowflake_clock_state, tmp_path
):
    now_ms = SnowflakeIdGenerator.EPOCH_MS + 1_000
    monkeypatch.setattr(SnowflakeIdGenerator, "_now_ms", staticmethod(lambda: now_ms))
    db_path = tmp_path / "ids.duckdb"

    with duckdb.connect(db_path.as_posix()) as con:
        con.execute("CREATE TABLE generated_ids (id BIGINT PRIMARY KEY)")
        generated_ids = [SnowflakeIdGenerator().generate() for _ in range(2)]
        con.executemany(
            "INSERT INTO generated_ids VALUES (?)",
            [(generated_id,) for generated_id in generated_ids],
        )
        assert con.execute("SELECT id FROM generated_ids ORDER BY id").fetchall() == [
            (generated_id,) for generated_id in generated_ids
        ]
