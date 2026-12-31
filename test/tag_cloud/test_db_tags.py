from __future__ import annotations

import os

import duckdb
import pytest

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.db.query_cancelled_error import QueryCancelledError
from MyVideoExplorer.settings.settings_state import SettingsState


class MockTagState:
    tags: list[dict[str, str]] = []
    json_util = type("Json", (), {"load_json": staticmethod(lambda _path: {})})()
    normalize_tags = staticmethod(SettingsState.normalize_tags)

    def __init__(self, media_configs, db_paths):
        self.media_configs = media_configs
        self.db_paths = db_paths

    def get_db_path(self, config):
        return self.db_paths[config["path"]]

    def set_tags(self, tags):
        self.tags = tags


def _create_cross_database_tag_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "MyVideoExplorer.db.db_tags.backup_database", lambda _path: None
    )
    media_roots = [tmp_path / "first", tmp_path / "second"]
    db_paths = {}
    file_paths = []
    for index, media_root in enumerate(media_roots):
        media_root.mkdir()
        file_path = media_root / f"film_{index}.mkv"
        file_path.touch()
        db_path = tmp_path / f"media_{index}.db"
        DbMigrations(str(db_path)).run_migrations()
        with duckdb.connect(str(db_path)) as con:
            con.execute(
                "INSERT INTO media_file (id, file_path, user_tags) VALUES (?, ?, ?)",
                (SnowflakeIdGenerator().generate(), file_path.as_posix(), ["Favorite"]),
            )
        db_paths[str(media_root)] = str(db_path)
        file_paths.append(file_path)

    state = MockTagState(
        [{"path": str(root)} for root in media_roots],
        db_paths,
    )
    catalog_path = tmp_path / "tag_catalog.db"
    tags = DbTags(state, catalog_path)
    assert tags.add_catalog_tag("Favorite", "#ff0000")
    return state, catalog_path, tags, db_paths, file_paths


def _create_single_database_tag_fixture(tmp_path, *, insert_row=True, db_service=None):
    """Create one migrated media DB with one indexed file and a DbTags store."""
    media_root = tmp_path / "media"
    media_root.mkdir()
    file_path = media_root / "film.mkv"
    file_path.touch()
    db_path = tmp_path / "media.db"
    DbMigrations(str(db_path)).run_migrations()
    if insert_row:
        with duckdb.connect(str(db_path)) as con:
            con.execute(
                "INSERT INTO media_file (id, file_path, user_tags) VALUES (?, ?, ?)",
                (SnowflakeIdGenerator().generate(), file_path.as_posix(), []),
            )
    state = MockTagState([{"path": str(media_root)}], {str(media_root): str(db_path)})
    tags = DbTags(state, tmp_path / "tag_catalog.db", db_service=db_service)
    return file_path, db_path, tags


def test_tag_count_query_should_use_writable_media_connection_configuration(
    tmp_path,
):
    db_service = MediaDatabaseService()
    _file_path, db_path, tags = _create_single_database_tag_fixture(
        tmp_path, db_service=db_service
    )

    with duckdb.connect(db_path.as_posix()):
        assert tags.get_tag_counts() == {}


def test_media_tags_and_catalog_counts_across_media_databases(tmp_path):
    file_path, _db_path, tags = _create_single_database_tag_fixture(tmp_path)

    second_root = tmp_path / "second_media"
    second_root.mkdir()
    second_file = second_root / "second_film.mkv"
    second_file.touch()
    second_db_path = tmp_path / "second_media.db"
    DbMigrations(str(second_db_path)).run_migrations()
    with duckdb.connect(str(second_db_path)) as con:
        con.execute(
            "INSERT INTO media_file (id, file_path, user_tags) VALUES (?, ?, ?)",
            (SnowflakeIdGenerator().generate(), second_file.as_posix(), ["Favorite"]),
        )

    tags.settings_state.media_configs.append({"path": str(second_root)})
    tags.settings_state.db_paths[str(second_root)] = str(second_db_path)
    assert tags.add_catalog_tag("Favorite", "#ff0000")
    assert tags.set_tag_color("Favorite", "#112233")
    assert tags.list_tags() == [{"tag": "Favorite", "color": "#112233"}]

    assert tags.get_tags(str(file_path)) == []
    assert tags.set_tags(str(file_path), ["Favorite", "Rewatch"])
    assert tags.get_tags(str(file_path)) == ["Favorite", "Rewatch"]
    assert tags.get_tag_counts() == {"favorite": 2, "rewatch": 1}

    tags.replace_catalog(
        [{"tag": "Loved", "color": "#ff0000"}],
        {"Favorite": "Loved"},
        ["Rewatch"],
    )
    assert tags.get_tags(str(file_path)) == ["Loved"]
    assert tags.get_tags(str(second_file)) == ["Loved"]
    assert tags.get_tag_counts() == {"loved": 2}


def test_set_tags_should_normalize_user_values_before_database_write(
    tmp_path, monkeypatch
):
    _state, _catalog_path, tags, _db_paths, file_paths = (
        _create_cross_database_tag_fixture(tmp_path, monkeypatch)
    )

    assert tags.set_tags(str(file_paths[0]), [" Favorite ", None, 42])

    assert tags.get_tags(str(file_paths[0])) == ["Favorite", "42"]


def test_user_tags_case_matching_should_follow_host_path_rules(tmp_path):
    media_root = tmp_path / "media"
    media_root.mkdir()
    indexed_path = media_root / "Film.mkv"
    indexed_path.touch()
    case_variant_path = indexed_path.with_name("film.mkv")
    db_path = tmp_path / "media.db"
    DbMigrations(str(db_path)).run_migrations()
    with duckdb.connect(str(db_path)) as con:
        con.execute(
            "INSERT INTO media_file (id, file_path, user_tags) VALUES (?, ?, ?)",
            (SnowflakeIdGenerator().generate(), indexed_path.as_posix(), []),
        )
    state = MockTagState([{"path": str(media_root)}], {str(media_root): str(db_path)})
    tags = DbTags(state, tmp_path / "tag_catalog.db")
    if os.name == "nt":
        assert tags.get_tags(case_variant_path.as_posix()) == []
        assert tags.set_tags(case_variant_path.as_posix(), ["Separate"])
        assert tags.get_tags(indexed_path.as_posix()) == ["Separate"]
    else:
        assert tags.get_tags(case_variant_path.as_posix()) is None
        assert tags.set_tags(case_variant_path.as_posix(), ["Separate"])
        assert tags.get_tags(indexed_path.as_posix()) == []
        assert tags.get_tags(case_variant_path.as_posix()) == ["Separate"]


def test_db_tags_caching_and_invalidation(tmp_path):
    file_path, _db_path, tags = _create_single_database_tag_fixture(
        tmp_path, insert_row=True
    )
    tags.add_catalog_tag("Action", "#ff0000")

    # Catalog cache
    listed = tags.list_tags()
    assert listed == [{"tag": "Action", "color": "#ff0000"}]

    # Counts before any tags assigned
    counts1 = tags.get_tag_counts()
    assert counts1 == {}

    # Assigning tags is reflected in counts and colors update propagates
    tags.set_tags(str(file_path), ["Action"])
    counts2 = tags.get_tag_counts()
    assert counts2 == {"action": 1}

    # Updating color updates catalog and repopulates state
    tags.set_tag_color("Action", "#00ff00")
    assert tags.list_tags() == [{"tag": "Action", "color": "#00ff00"}]


def test_db_tags_unindexed_file_and_case_insensitivity(tmp_path):
    _file_path, _db_path, tags = _create_single_database_tag_fixture(
        tmp_path, insert_row=False
    )
    file_path = tmp_path / "media" / "film.mkv"

    # File was not inserted in media_file initially
    assert tags.get_tags(str(file_path)) is None
    # Setting tags creates the row
    assert tags.set_tags(str(file_path), ["Sci-Fi", "Classic"])
    assert tags.get_tags(str(file_path)) == ["Sci-Fi", "Classic"]
    # Path with different casing matches
    cased_path = str(file_path).upper()
    assert tags.get_tags(cased_path) == ["Sci-Fi", "Classic"]
    assert tags.set_tags(cased_path, ["Sci-Fi"])
    assert tags.get_tags(str(file_path)) == ["Sci-Fi"]
    assert tags.get_tag_counts() == {"sci-fi": 1}


def test_replace_catalog_should_honour_cancellation_hook(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "MyVideoExplorer.db.db_tags.backup_database", lambda _path: None
    )
    media_root = tmp_path / "media"
    media_root.mkdir()
    db_path = tmp_path / "media.db"
    DbMigrations(str(db_path)).run_migrations()
    state = MockTagState([{"path": str(media_root)}], {str(media_root): str(db_path)})
    cancellation = QueryCancellation()
    cancellation.cancel()
    tags = DbTags(state, tmp_path / "tag_catalog.db", cancellation=cancellation)
    tags.add_catalog_tag("Favorite", "#ff0000")

    with pytest.raises(QueryCancelledError):
        tags.replace_catalog(
            [{"tag": "Loved", "color": "#00ff00"}],
            {"Favorite": "Loved"},
            [],
        )

    # Nothing was written: catalog unchanged, no pending journal entry.
    assert tags.list_tags() == [{"tag": "Favorite", "color": "#ff0000"}]
    with duckdb.connect(str(tmp_path / "tag_catalog.db"), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM tag_update_journal").fetchone() == (0,)


def test_db_tags_without_cancellation_hook_behaves_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "MyVideoExplorer.db.db_tags.backup_database", lambda _path: None
    )
    state, _catalog_path, tags, _db_paths, file_paths = (
        _create_cross_database_tag_fixture(tmp_path, monkeypatch)
    )
    assert tags.cancellation is None
    tags.replace_catalog(
        [{"tag": "Loved", "color": "#00ff00"}],
        {"Favorite": "Loved"},
        [],
    )
    assert all(tags.get_tags(str(p)) == ["Loved"] for p in file_paths)


def test_db_migrations_should_recheck_applied_versions_on_repeated_call(tmp_path):
    db_path = tmp_path / "migrated.db"
    migration = DbMigrations(db_path.as_posix())
    migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        applied_before = con.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()

    migration.run_migrations()

    with duckdb.connect(db_path.as_posix()) as con:
        assert (
            con.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
            == applied_before
        )


def test_cross_database_tag_update_should_recover_after_second_database_failure(
    tmp_path, monkeypatch
):
    state, catalog_path, tags, db_paths, file_paths = (
        _create_cross_database_tag_fixture(tmp_path, monkeypatch)
    )
    update_media_assignments = DbTags._update_media_assignments

    def fail_after_first_database(self, renamed, deleted, media_db_paths=None):
        update_media_assignments(
            self, renamed, deleted, media_db_paths[:1] if media_db_paths else None
        )
        raise RuntimeError("second media database unavailable")

    monkeypatch.setattr(DbTags, "_update_media_assignments", fail_after_first_database)
    with pytest.raises(RuntimeError, match="second media database unavailable"):
        tags.replace_catalog(
            [{"tag": "Loved", "color": "#00ff00"}],
            {"Favorite": "Loved"},
            [],
        )

    for db_path, file_path, expected_tags in zip(
        db_paths.values(), file_paths, [["Loved"], ["Favorite"]], strict=True
    ):
        with duckdb.connect(db_path, read_only=True) as con:
            assert con.execute(
                "SELECT user_tags FROM media_file WHERE file_path = ?",
                [file_path.as_posix()],
            ).fetchone() == (expected_tags,)

    monkeypatch.setattr(DbTags, "_update_media_assignments", update_media_assignments)
    recovered = DbTags(state, catalog_path)

    assert recovered.list_tags() == [{"tag": "Loved", "color": "#00ff00"}]
    for db_path, file_path in zip(db_paths.values(), file_paths, strict=True):
        with duckdb.connect(db_path, read_only=True) as con:
            assert con.execute(
                "SELECT user_tags FROM media_file WHERE file_path = ?",
                [file_path.as_posix()],
            ).fetchone() == (["Loved"],)


def test_cross_database_tag_update_should_recover_after_catalog_write_failure(
    tmp_path, monkeypatch
):
    state, catalog_path, tags, db_paths, file_paths = (
        _create_cross_database_tag_fixture(tmp_path, monkeypatch)
    )
    publish_tag_catalog = DbTags._publish_tag_catalog

    def fail_catalog_write(self, _tags):
        raise RuntimeError("catalog write interrupted")

    monkeypatch.setattr(DbTags, "_publish_tag_catalog", fail_catalog_write)
    with pytest.raises(RuntimeError, match="catalog write interrupted"):
        tags.replace_catalog(
            [{"tag": "Loved", "color": "#00ff00"}],
            {"Favorite": "Loved"},
            [],
        )

    for db_path, file_path in zip(db_paths.values(), file_paths, strict=True):
        with duckdb.connect(db_path, read_only=True) as con:
            assert con.execute(
                "SELECT user_tags FROM media_file WHERE file_path = ?",
                [file_path.as_posix()],
            ).fetchone() == (["Loved"],)
    with duckdb.connect(str(catalog_path), read_only=True) as con:
        assert con.execute("SELECT tag FROM tags").fetchall() == [("Favorite",)]
        assert con.execute("SELECT count(*) FROM tag_update_journal").fetchone() == (1,)

    monkeypatch.setattr(DbTags, "_publish_tag_catalog", publish_tag_catalog)
    recovered = DbTags(state, catalog_path)

    assert recovered.list_tags() == [{"tag": "Loved", "color": "#00ff00"}]
    assert all(
        recovered.get_tags(str(file_path)) == ["Loved"] for file_path in file_paths
    )
