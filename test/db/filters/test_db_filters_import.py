from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import duckdb
import pytest

from MyVideoExplorer.db.filters.db_filters import DbFilters


def _create_filter_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DbFilters:
    monkeypatch.setattr(
        "MyVideoExplorer.db.filters.db_filters.backup_database", lambda _: None
    )
    state = SimpleNamespace(media_configs=[], get_db_path=lambda _config: "")
    return DbFilters(state, db_path=tmp_path / "filter_catalog.db")


def _create_media_database(db_path: Path, records: list[tuple[int, str]]) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute("CREATE TABLE media_file (id BIGINT, file_path VARCHAR)")
        con.executemany("INSERT INTO media_file VALUES (?, ?)", records)


def _manual_item(root: Path, media_id: int, rel_path: str) -> dict[str, Any]:
    return {
        "media_folder": root.as_posix(),
        "media_id": media_id,
        "rel_path": rel_path,
        "status": "exists",
    }


def _get_filter(store: DbFilters, name: str) -> dict[str, Any]:
    filter_config = store.get_filter(name)
    assert filter_config is not None
    return filter_config


def test_resolve_manual_items_should_preserve_interleaved_library_order(
    tmp_path: Path,
) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    first_db = tmp_path / "first.duckdb"
    second_db = tmp_path / "second.duckdb"
    first_root.mkdir()
    second_root.mkdir()
    _create_media_database(
        first_db,
        [
            (1, (first_root / "one.mkv").as_posix()),
            (2, (first_root / "three.mkv").as_posix()),
        ],
    )
    _create_media_database(second_db, [(3, (second_root / "two.mkv").as_posix())])
    state = SimpleNamespace(
        media_configs=[
            {"path": first_root.as_posix(), "db_path": first_db.as_posix()},
            {"path": second_root.as_posix(), "db_path": second_db.as_posix()},
        ],
        get_db_path=lambda config: config["db_path"],
    )
    store = DbFilters(state, db_path=tmp_path / "filter_catalog.db")
    manual_items = [
        {"media_folder": first_root.as_posix(), "rel_path": "one.mkv"},
        {"media_folder": second_root.as_posix(), "rel_path": "unresolved.mkv"},
        {"media_folder": second_root.as_posix(), "rel_path": "two.mkv"},
        {"media_folder": first_root.as_posix(), "rel_path": "three.mkv"},
    ]

    resolved = store.resolve_manual_items(manual_items)

    assert [item["rel_path"] for item in resolved] == [
        "one.mkv",
        "unresolved.mkv",
        "two.mkv",
        "three.mkv",
    ]
    assert [(item["media_id"], item["status"]) for item in resolved] == [
        (1, "exists"),
        (0, "missing"),
        (3, "exists"),
        (2, "exists"),
    ]


def test_save_filter_with_missing_manual_id_should_require_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)

    store.save_filter(
        "Manual",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": "/library",
                "media_id": None,
                "rel_path": "unresolved.mkv",
                "status": "exists",
            }
        ],
    )

    assert store.get_manual_items("Manual") == [
        {
            "media_folder": "/library",
            "media_id": 0,
            "rel_path": "unresolved.mkv",
            "status": "missing",
        }
    ]
    assert _get_filter(store, "Manual")["needs_rebuild"] is True


def test_save_filter_should_distinguish_omitted_and_cleared_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)
    group_id = store.create_group("Imported")
    store.save_filter("Grouped", [], group_id=group_id)

    store.save_filter("Grouped", [])
    assert _get_filter(store, "Grouped")["group_id"] == group_id

    store.save_filter("Grouped", [], group_id=None)
    assert _get_filter(store, "Grouped")["group_id"] is None


def test_replace_all_should_match_case_only_rename_and_preserve_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)
    store.save_filter("Alpha", [])
    with store._connect() as con:
        original_row = con.execute(
            "SELECT filter_id FROM media_filters WHERE name = 'Alpha'"
        ).fetchone()
    assert original_row is not None
    original_id = original_row[0]

    store.replace_all([{"name": "alpha", "filters": []}])

    filters = store.list_filters()
    assert [item["name"] for item in filters] == ["alpha"]
    with store._connect() as con:
        assert con.execute(
            "SELECT filter_id FROM media_filters WHERE name = 'alpha'"
        ).fetchone() == (original_id,)


def test_replace_all_with_case_only_duplicate_names_should_fail_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)
    store.save_filter("Keep", [{"filter": "Folder", "value": "old"}])

    with pytest.raises(ValueError, match="Duplicate"):
        store.replace_all(
            [
                {"name": "First", "filters": []},
                {"name": "first", "filters": []},
            ]
        )

    assert [item["name"] for item in store.list_filters()] == ["Keep"]
    assert _get_filter(store, "Keep")["filters"] == [
        {"filter": "Folder", "value": "old"}
    ]


def test_replace_all_should_clear_only_explicitly_provided_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)
    group_id = store.create_group("Imported")
    store.save_filter("Grouped", [], group_id=group_id)

    store.replace_all([{"name": "Grouped", "filters": []}])
    assert _get_filter(store, "Grouped")["group_id"] == group_id

    store.replace_all([{"name": "Grouped", "filters": [], "group_id": None}])
    assert _get_filter(store, "Grouped")["group_id"] is None


def test_replace_all_should_restore_explicit_visibility(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)
    store.save_filter("Hidden", [], is_visible=False)

    store.replace_all([{"name": "Hidden", "filters": []}])
    assert _get_filter(store, "Hidden")["is_visible"] is False

    store.replace_all([{"name": "Hidden", "filters": [], "is_visible": True}])

    assert _get_filter(store, "Hidden")["is_visible"] is True


def test_replace_all_should_replace_manual_order_and_normalize_missing_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)
    first = _manual_item(Path("/library"), 1, "one.mkv")
    second = _manual_item(Path("/library"), 2, "two.mkv")
    store.save_filter("Manual", [], sort_option="manual", manual_items=[first, second])

    store.replace_all(
        [
            {
                "name": "Manual",
                "filters": [],
                "sort_option": "manual",
                "manual_items": [second, first],
            }
        ]
    )
    assert store.get_manual_items("Manual") == [second, first]

    store.replace_all(
        [
            {
                "name": "Manual",
                "filters": [],
                "sort_option": "manual",
                "manual_items": [
                    {
                        "media_folder": "/library",
                        "media_id": None,
                        "rel_path": "unresolved.mkv",
                        "status": "exists",
                    }
                ],
            }
        ]
    )
    assert store.get_manual_items("Manual")[0]["status"] == "missing"
    assert _get_filter(store, "Manual")["needs_rebuild"] is True


def test_replace_all_with_invalid_name_should_roll_back_prior_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _create_filter_store(tmp_path, monkeypatch)
    store.save_filter("Keep", [{"filter": "Folder", "value": "old"}])

    with pytest.raises(ValueError):
        store.replace_all(
            [
                {"name": "Keep", "filters": [{"filter": "Folder", "value": "new"}]},
                {"name": "Invalid/Name", "filters": []},
            ]
        )

    assert [item["name"] for item in store.list_filters()] == ["Keep"]
    assert _get_filter(store, "Keep")["filters"] == [
        {"filter": "Folder", "value": "old"}
    ]
