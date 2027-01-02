from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import duckdb
import pytest

from MyVideoExplorer.db.filters.db_filters import DbFilters
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.db.query_cancelled_error import QueryCancelledError


def _create_media_db(db_path: Path, records: list[tuple[int, str]]) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(db_path.as_posix()) as con:
        con.execute(
            "CREATE TABLE media_file ("
            "id BIGINT, file_path VARCHAR, title VARCHAR, "
            "last_played DATE, qty_played BIGINT)"
        )
        if records:
            con.executemany(
                "INSERT INTO media_file VALUES (?, ?, ?, NULL, 0)",
                [
                    (media_id, file_path, Path(file_path).stem)
                    for media_id, file_path in records
                ],
            )


def _make_filter_store(
    tmp_path: Path,
    libraries: list[tuple[Path, Path, list[tuple[int, str]] | None]],
) -> DbFilters:
    configs: list[dict[str, str]] = []
    for root, db_path, records in libraries:
        root.mkdir(parents=True, exist_ok=True)
        if records is not None:
            _create_media_db(db_path, records)
        configs.append({"path": root.as_posix(), "db_path": db_path.as_posix()})

    state = SimpleNamespace(
        media_configs=configs,
        get_db_path=lambda config: config["db_path"],
    )
    return DbFilters(state, db_path=tmp_path / "filter_catalog.db")


def _manual_item(root: Path, media_id: int, filename: str) -> dict[str, Any]:
    return {
        "media_folder": root.as_posix(),
        "media_id": media_id,
        "rel_path": filename,
        "status": "exists",
    }


def test_refresh_filter_with_missing_library_should_preserve_manual_list(
    tmp_path: Path,
) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    first_db = tmp_path / "first.duckdb"
    second_db = tmp_path / "second.duckdb"
    store = _make_filter_store(
        tmp_path,
        [
            (first_root, first_db, [(1, (first_root / "Known.mkv").as_posix())]),
            (second_root, second_db, None),
        ],
    )
    store.save_filter(
        "Manual",
        [],
        sort_option="manual",
        manual_items=[
            _manual_item(first_root, 1, "Known.mkv"),
            {
                "media_folder": second_root.as_posix(),
                "media_id": 0,
                "rel_path": "Unavailable.mkv",
                "status": "missing",
            },
        ],
    )
    with store._connect() as con:
        con.execute("UPDATE media_filters SET total_count = 42 WHERE name = 'Manual'")

    with pytest.raises(FileNotFoundError, match="second.duckdb"):
        store.refresh_filter("Manual")

    assert store.get_manual_items("Manual") == [
        _manual_item(first_root, 1, "Known.mkv"),
        {
            "media_folder": second_root.as_posix(),
            "media_id": 0,
            "rel_path": "Unavailable.mkv",
            "status": "missing",
        },
    ]
    refreshed = store.get_filter("Manual")
    assert refreshed is not None
    assert refreshed["total_count"] == 42
    assert refreshed["needs_rebuild"] is True


def test_refresh_filter_with_valid_empty_database_should_accept_empty_results(
    tmp_path: Path,
) -> None:
    root = tmp_path / "empty"
    store = _make_filter_store(
        tmp_path,
        [(root, tmp_path / "empty.duckdb", [])],
    )
    store.save_filter(
        "Manual",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": root.as_posix(),
                "media_id": 0,
                "rel_path": "NoLongerPresent.mkv",
                "status": "missing",
            }
        ],
    )

    refreshed = store.refresh_filter("Manual")

    assert refreshed["total_count"] == 0
    assert refreshed["needs_rebuild"] is False
    assert store.get_manual_items("Manual") == []


def test_refresh_filter_missing_library_outside_media_scope_should_succeed(
    tmp_path: Path,
) -> None:
    available_root = tmp_path / "available"
    missing_root = tmp_path / "missing"
    store = _make_filter_store(
        tmp_path,
        [
            (
                available_root,
                tmp_path / "available.duckdb",
                [(1, (available_root / "Known.mkv").as_posix())],
            ),
            (missing_root, tmp_path / "missing.duckdb", None),
        ],
    )
    item = _manual_item(available_root, 1, "Known.mkv")
    store.save_filter(
        "Selected",
        [{"filter": "Media", "value": available_root.as_posix()}],
        sort_option="manual",
        manual_items=[item],
    )

    refreshed = store.refresh_filter("Selected")

    assert refreshed["total_count"] == 0
    assert store.get_manual_items("Selected") == [item]


@pytest.mark.parametrize("mutation", ["edit", "rename", "delete"])
def test_refresh_filter_changed_during_query_should_not_overwrite_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    monkeypatch.setattr(
        "MyVideoExplorer.db.filters.db_filters.backup_database", lambda _: None
    )
    root = tmp_path / "library"
    db_path = tmp_path / "library.duckdb"
    store = _make_filter_store(
        tmp_path,
        [
            (
                root,
                db_path,
                [
                    (1, (root / "First.mkv").as_posix()),
                    (2, (root / "Second.mkv").as_posix()),
                ],
            )
        ],
    )
    first_item = _manual_item(root, 1, "First.mkv")
    second_item = _manual_item(root, 2, "Second.mkv")
    store.save_filter("Manual", [], sort_option="manual", manual_items=[first_item])
    matching_videos = store.db_filter.matching_videos

    def mutate_during_query(criteria: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if mutation == "edit":
            store.save_filter(
                "Manual", criteria, sort_option="manual", manual_items=[second_item]
            )
        elif mutation == "rename":
            store.save_filter(
                "Renamed", criteria, original_name="Manual", sort_option="manual"
            )
        else:
            store.delete_filter("Manual")
        return matching_videos(criteria)

    monkeypatch.setattr(store.db_filter, "matching_videos", mutate_during_query)

    with pytest.raises(RuntimeError, match="changed during refresh"):
        store.refresh_filter("Manual")

    if mutation == "edit":
        assert store.get_manual_items("Manual") == [second_item]
    elif mutation == "rename":
        assert store.get_manual_items("Renamed") == [first_item]
    else:
        assert store.get_filter("Manual") is None
        with store._connect() as con:
            assert con.execute(
                "SELECT count(*) FROM filter_manual_list"
            ).fetchone() == (0,)


def test_refresh_filter_stale_mark_during_query_should_preserve_rebuild_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "library"
    db_path = tmp_path / "library.duckdb"
    store = _make_filter_store(
        tmp_path,
        [(root, db_path, [(1, (root / "Movie.mkv").as_posix())])],
    )
    store.save_filter(
        "Manual",
        [],
        sort_option="manual",
        manual_items=[_manual_item(root, 1, "Movie.mkv")],
    )
    matching_videos = store.db_filter.matching_videos

    def replace_media_id_during_query(
        criteria: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        with duckdb.connect(db_path.as_posix()) as con:
            con.execute("UPDATE media_file SET id = 2 WHERE id = 1")
        assert store.mark_manual_items_stale(root.as_posix()) == ["Manual"]
        return matching_videos(criteria)

    monkeypatch.setattr(
        store.db_filter, "matching_videos", replace_media_id_during_query
    )

    with pytest.raises(RuntimeError, match="changed during refresh"):
        store.refresh_filter("Manual")

    assert store.get_manual_items("Manual") == [
        {
            "media_folder": root.as_posix(),
            "media_id": 1,
            "rel_path": "Movie.mkv",
            "status": "missing",
        }
    ]
    refreshed = store.get_filter("Manual")
    assert refreshed is not None
    assert refreshed["needs_rebuild"] is True


def test_refresh_filter_cancellation_during_count_should_preserve_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "library"
    db_path = tmp_path / "library.duckdb"
    store = _make_filter_store(
        tmp_path,
        [(root, db_path, [(1, (root / "Movie.mkv").as_posix())])],
    )
    store.save_filter("Manual", [], sort_option="manual")
    before = store.get_filter("Manual")
    cancellation = QueryCancellation()

    def cancel_during_count(
        _criteria: list[dict[str, Any]],
        cancellation: QueryCancellation | None = None,
    ) -> dict[str, int]:
        assert cancellation is not None
        cancellation.cancel()
        cancellation.raise_if_cancelled()
        return {}

    monkeypatch.setattr(
        store.db_filter,
        "count_filtered_media_folders",
        cancel_during_count,
    )

    with pytest.raises(QueryCancelledError):
        store.refresh_filter("Manual", cancellation=cancellation)

    assert store.get_filter("Manual") == before
