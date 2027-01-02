from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.filters.db_filters import DbFilters
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


def _create_media_db(
    path: Path, media_root: str, records: list[tuple[str, str, str]]
) -> None:
    with duckdb.connect(path.as_posix()) as con:
        con.execute(
            "CREATE TABLE media_file "
            "(media_path TEXT, file_path TEXT, type TEXT, title TEXT)"
        )
        con.executemany(
            "INSERT INTO media_file (media_path, file_path, type, title) "
            "VALUES (?, ?, ?, ?)",
            [(media_root, *record) for record in records],
        )


def test_saved_filter_store_migrates_once_and_preserves_criteria(tmp_path):
    db_path = tmp_path / "filter_catalog.db"
    settings = SimpleNamespace(media_configs=[])

    store = DbFilters(settings, db_path)
    store.save_filter("Legacy", [{"filter": "title", "value": "old"}])
    assert store.list_filters()[0]["name"] == "Legacy"

    store.save_filter("New", [])
    reopened = DbFilters(settings, db_path)

    assert [item["name"] for item in reopened.list_filters()] == ["Legacy", "New"]


def test_mark_group_as_system_uses_the_filter_store_api(tmp_path):
    store = DbFilters(SimpleNamespace(media_configs=[]), tmp_path / "filters.db")
    group_id = store.create_group("Imported")

    store.mark_group_as_system(group_id)

    group = next(
        group for group in store.list_groups() if group["group_id"] == group_id
    )
    assert group["is_system"] is True
    with pytest.raises(ValueError, match="System filter groups cannot be renamed"):
        store.rename_group(group_id, "Renamed")
    with pytest.raises(ValueError, match="System filter groups cannot be deleted"):
        store.delete_group(group_id)


def test_filter_catalog_migration_adds_manual_fields_to_existing_catalog(tmp_path):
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

    existing = store.get_filter("Existing")
    assert existing is not None
    assert {
        key: existing[key]
        for key in (
            "name",
            "filters",
            "folder_counts",
            "total_count",
            "sort_option",
            "needs_rebuild",
        )
    } == {
        "name": "Existing",
        "filters": [],
        "folder_counts": {},
        "total_count": None,
        "sort_option": "default",
        "needs_rebuild": False,
    }
    assert existing["group_id"] is None
    assert existing["group_name"] is None
    assert existing["is_system"] is False
    assert existing["is_visible"] is True
    assert existing["last_modified"] is not None
    assert store.get_manual_items("Existing") == []


def test_refresh_filter_counts_stores_folder_map_total_and_selected_count(tmp_path):
    media_a_db = tmp_path / "media_a.db"
    media_b_db = tmp_path / "media_b.db"
    _create_media_db(
        media_a_db,
        "/media/a",
        [
            ("/media/a/Movie/Feature/one.mp4", "video", "Alpha"),
            ("/media/a/Other/two.mp4", "video", "Beta"),
            ("/media/a/Movie/Feature/part2.mp4", "video", "Alpha"),
            ("/media/a/Movie/Feature/poster.jpg", "image", "Alpha"),
        ],
    )
    _create_media_db(
        media_b_db,
        "/media/b",
        [("/media/b/Movie/three.mp4", "video", "Alpha")],
    )

    settings = SimpleNamespace(
        media_configs=[
            {"path": "/media/a", "db": media_a_db.as_posix()},
            {"path": "/media/b", "db": media_b_db.as_posix()},
        ],
        get_db_path=lambda config: config["db"],
    )
    store = DbFilters(
        settings,
        tmp_path / "filters.db",
        FileUtils(),
    )
    store.save_filter("Alpha", [{"filter": "title", "value": "alpha"}])

    result = store.refresh_filter("Alpha")
    assert result["folder_counts"] == {"/media/a": 2, "/media/b": 1}
    assert result["total_count"] == 3
    assert store.get_display_count("Alpha") == 3
    assert store.get_display_count("Alpha", ["/media/a"]) == 2
    assert store.get_display_count("Alpha", ["/media/a", "/media/b"]) == 3


def test_renaming_filter_preserves_cached_counts_when_criteria_are_unchanged(
    tmp_path,
):
    db_path = tmp_path / "filter_catalog.db"
    settings = SimpleNamespace(media_configs=[])
    store = DbFilters(settings, db_path)
    store.save_filter("Old", [])
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "UPDATE media_filters SET folder_counts = map(['root'], [12]), "
            "total_count = 12 WHERE name = 'Old'"
        )

    store.save_filter("Renamed", [], original_name="Old")

    renamed = store.get_filter("Renamed")
    assert renamed is not None
    assert renamed["folder_counts"] == {"root": 12}
    assert renamed["total_count"] == 12


@pytest.fixture(scope="module")
def manual_media_db_template(tmp_path_factory):
    """Build one migrated media DB with two playlist rows for the module."""
    template_dir = tmp_path_factory.mktemp("manual_media")
    media_db = template_dir / "manual_media.db"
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
    return media_db


@pytest.fixture
def manual_filter_store(manual_media_db_template, tmp_path):
    """Copy the shared media DB per test and build a DbFilters store."""
    media_db = tmp_path / "manual_media.db"
    shutil.copy2(manual_media_db_template, media_db)
    settings = SimpleNamespace(
        media_configs=[{"path": "/media/a", "db": media_db.as_posix()}],
        get_db_path=lambda config: config["db"],
    )
    return DbFilters(settings, tmp_path / "manual_filters.db")


def test_manual_filter_refresh_preserves_order_and_appends_new_matches(
    manual_filter_store,
):
    store = manual_filter_store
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

    refreshed = store.refresh_filter("Playlist")

    assert refreshed["sort_option"] == "manual"
    assert refreshed["needs_rebuild"] is False
    assert [
        (item["media_id"], item["rel_path"])
        for item in store.get_manual_items("Playlist")
    ] == [
        (102, "Group/Beta.mp4"),
        (101, "Group/Alpha.mp4"),
    ]
    with duckdb.connect(store.path_utils.normalize_path(store.db_path)) as con:
        assert con.execute(
            "SELECT order_index FROM filter_manual_list ORDER BY order_index"
        ).fetchall() == [(1,), (2,)]


def test_filter_export_snapshot_captures_filters_groups_and_manual_order(
    manual_filter_store,
):
    store = manual_filter_store
    group_id = store.create_group("Playlists")
    store.save_filter(
        "Manual",
        [{"filter": "title", "value": "group"}],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": "/media/a",
                "media_id": 102,
                "rel_path": "Group/Beta.mp4",
            },
            {
                "media_folder": "/media/a",
                "media_id": 101,
                "rel_path": "Group/Alpha.mp4",
            },
        ],
        group_id=group_id,
        is_visible=False,
    )
    store.save_filter("System", [], is_system=True)

    snapshot = store.get_export_snapshot()

    assert (group_id, "Playlists", False) in snapshot.groups
    assert {name for _, name, is_system in snapshot.groups if is_system} == {
        "Edited Recently",
        "Favorites",
        "Watchlist",
    }
    assert [item.name for item in snapshot.filters] == ["Manual", "System"]
    manual = snapshot.filters[0]
    assert manual.group_name == "Playlists"
    assert manual.is_visible is False
    assert manual.criteria_json == '[{"filter":"title","value":"group"}]'
    assert manual.manual_items == (
        ("/media/a", "Group/Beta.mp4"),
        ("/media/a", "Group/Alpha.mp4"),
    )

    store.rename_group(group_id, "Renamed")
    assert (group_id, "Playlists", False) in snapshot.groups


def test_scan_marks_only_missing_manual_rows_and_refresh_removes_them(
    manual_filter_store,
):
    store = manual_filter_store
    store.save_filter(
        "Playlist",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": "/media/a",
                "media_id": 101,
                "rel_path": "Group/Alpha.mp4",
            },
            {
                "media_folder": "/media/a",
                "media_id": 102,
                "rel_path": "Group/Beta.mp4",
            },
        ],
    )
    media_db = store.settings_state.media_configs[0]["db"]
    with duckdb.connect(media_db) as con:
        con.execute("DELETE FROM media_file WHERE id = 102")

    assert store.mark_manual_items_stale("/media/a") == ["Playlist"]
    assert [item["status"] for item in store.get_manual_items("Playlist")] == [
        "exists",
        "missing",
    ]
    stale_filter = store.get_filter("Playlist")
    assert stale_filter is not None
    assert stale_filter["needs_rebuild"] is True

    store.refresh_filter("Playlist")

    assert [item["media_id"] for item in store.get_manual_items("Playlist")] == [101]
    refreshed_filter = store.get_filter("Playlist")
    assert refreshed_filter is not None
    assert refreshed_filter["needs_rebuild"] is False


def test_scan_marks_changed_media_id_missing_and_refresh_relinks_it(
    manual_filter_store,
):
    store = manual_filter_store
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


def test_live_sort_modes_return_ordered_video_results(manual_filter_store):
    store = manual_filter_store

    results = store.db_filter.matching_videos([], sort_option="qty_played")

    assert [item["media_id"] for item in results] == [102, 101]
    assert all(item["status"] == "exists" for item in results)


def test_filter_rename_preserves_manual_rows_and_delete_cleans_them(
    manual_filter_store,
):
    store = manual_filter_store
    store.save_filter(
        "Before",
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

    store.save_filter("After", [], original_name="Before", sort_option="manual")
    assert len(store.get_manual_items("After")) == 1
    store.delete_filter("After")

    with duckdb.connect(store.path_utils.normalize_path(store.db_path)) as con:
        assert con.execute("SELECT count(*) FROM filter_manual_list").fetchone() == (0,)


def test_non_manual_refresh_does_not_change_persisted_manual_rows(
    manual_filter_store,
):
    store = manual_filter_store
    store.save_filter(
        "Changed Mode",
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
    store.save_filter(
        "Changed Mode",
        [],
        original_name="Changed Mode",
        sort_option="a_z",
    )
    before = store.get_manual_items("Changed Mode")

    refreshed = store.refresh_filter("Changed Mode")

    assert refreshed["sort_option"] == "a_z"
    assert store.get_manual_items("Changed Mode") == before


def test_mark_manual_items_stale_should_raise_for_unknown_folder(
    manual_filter_store,
):
    store = manual_filter_store

    with pytest.raises(ValueError, match="No configured media folder matches"):
        store.mark_manual_items_stale("/media/does-not-exist")


def test_mark_manual_items_stale_should_raise_when_media_db_is_missing(
    manual_filter_store,
):
    store = manual_filter_store
    media_db = Path(store.settings_state.media_configs[0]["db"])
    media_db.unlink()

    with pytest.raises(FileNotFoundError, match="manual_media.db"):
        store.mark_manual_items_stale("/media/a")


def test_mark_manual_items_stale_should_be_idempotent_for_already_missing(
    manual_filter_store,
):
    store = manual_filter_store
    store.save_filter(
        "Playlist",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": "/media/a",
                "media_id": 101,
                "rel_path": "Group/Alpha.mp4",
            },
            {
                "media_folder": "/media/a",
                "media_id": 999,
                "rel_path": "Group/Ghost.mp4",
            },
        ],
    )
    media_db = store.settings_state.media_configs[0]["db"]
    with duckdb.connect(media_db) as con:
        con.execute("DELETE FROM media_file WHERE id = 999")

    # 999 never resolves (file gone, id absent): marked missing first time...
    assert store.mark_manual_items_stale("/media/a") == ["Playlist"]
    assert [item["status"] for item in store.get_manual_items("Playlist")] == [
        "exists",
        "missing",
    ]
    # ...and the second run reports nothing (no-op), leaving rows untouched.
    assert store.mark_manual_items_stale("/media/a") == []
    assert [item["status"] for item in store.get_manual_items("Playlist")] == [
        "exists",
        "missing",
    ]


def test_mark_manual_items_stale_should_report_every_affected_filter(
    manual_filter_store,
):
    store = manual_filter_store
    for name in ("First", "Second"):
        store.save_filter(
            name,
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
    media_db = store.settings_state.media_configs[0]["db"]
    with duckdb.connect(media_db) as con:
        con.execute("DELETE FROM media_file WHERE id = 102")

    affected = store.mark_manual_items_stale("/media/a")

    assert sorted(affected) == ["First", "Second"]
    for name in ("First", "Second"):
        rebuilt = store.get_filter(name)
        assert rebuilt is not None
        assert rebuilt["needs_rebuild"] is True
        assert all(item["status"] == "missing" for item in store.get_manual_items(name))
