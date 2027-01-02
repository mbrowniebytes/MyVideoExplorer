from __future__ import annotations

import logging
import shutil
from unittest.mock import MagicMock

import duckdb
import pytest

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.db.query_cancelled_error import QueryCancelledError
from MyVideoExplorer.utils.filtering.filter_criteria_validation_error import (
    FilterCriteriaValidationError,
)
from MyVideoExplorer.utils.filtering.filter_criteria_value import (
    decode_custom_filter_value,
    encode_custom_filter_value,
    parse_last_played_filter_value,
    parse_qty_filter_value,
    sql_operator,
)


@pytest.fixture(scope="module")
def media_db_template(tmp_path_factory):
    """Build one migrated media database shared by the whole module."""
    template_dir = tmp_path_factory.mktemp("media_db")
    db_file = template_dir / "media_test.db"
    DbMigrations(str(db_file)).run_migrations()

    con = duckdb.connect(db_file.as_posix())
    con.execute(
        """
        INSERT INTO media_file (id, media_path, file_path, type, title, year, plot, score, rated, runtime, tags, genres, actors, directors)
        VALUES
        (1, '/media/movies', '/media/movies/The Matrix (1999)/matrix.mp4', 'movie', 'The Matrix', 1999, 'A computer hacker learns...', 8.7, 'R', 136, ['Favorite'], ['Sci-Fi', 'Action'], ['Keanu Reeves'], ['Lana Wachowski']),
        (2, '/media/movies', '/media/movies/Inception (2010)/inception.mkv', 'movie', 'Inception', 2010, 'A thief who steals corporate secrets...', 8.8, 'PG-13', 148, ['Rewatch'], ['Sci-Fi', 'Thriller'], ['Leonardo DiCaprio'], ['Christopher Nolan']),
        (3, '/media/movies', '/media/movies/The Godfather (1972)/godfather.mp4', 'movie', 'The Godfather', 1972, 'The aging patriarch...', 9.2, 'R', 175, [], ['Crime', 'Drama'], ['Marlon Brando', 'Al Pacino'], ['Francis Ford Coppola'])
        """
    )
    con.close()
    return db_file


@pytest.fixture
def test_media_db(media_db_template, tmp_path):
    """Copy the shared media database into each test's own directory."""
    db_file = tmp_path / "media_test.db"
    shutil.copy2(media_db_template, db_file)
    return db_file


def test_build_query_empty():
    db_filter = DbFilter(MagicMock())
    sql, params = db_filter.build_query([])
    assert "SELECT file_path FROM media_file" in sql
    assert "WHERE" not in sql
    assert "ORDER BY" not in sql
    assert params == []


@pytest.mark.parametrize("operator", ["=", "!=", ">", ">=", "<", "<="])
def test_custom_filter_value_round_trips_supported_operators(operator):
    serialized = encode_custom_filter_value(operator, "2000")

    parsed = decode_custom_filter_value(serialized)

    assert parsed is not None
    assert parsed.operator == operator
    assert parsed.value == "2000"


@pytest.mark.parametrize(
    "serialized",
    ["", "custom", "custom||2000", "custom|~|2000", "custom|>|"],
)
def test_custom_filter_value_rejects_malformed_values(serialized):
    assert decode_custom_filter_value(serialized) is None


@pytest.mark.parametrize("operator", ["=", "!=", ">", ">=", "<", "<="])
def test_sql_operator_passes_allowlisted_operators(operator):
    assert sql_operator(operator) == operator


@pytest.mark.parametrize(
    "forged",
    ["DROP", "'; --", "1=1; DROP TABLE", ">= OR", None, "", "IS"],
)
def test_sql_operator_rejects_forged_operators(forged):
    with pytest.raises(FilterCriteriaValidationError):
        sql_operator(forged)


def test_qty_filter_value_normalizes_presets_custom_and_malformed_values():
    assert parse_qty_filter_value("<12") is not None
    assert parse_qty_filter_value(">100") is not None
    qty = parse_qty_filter_value("custom|!=|3")
    assert qty is not None
    assert qty.value == 3
    assert parse_qty_filter_value("custom|>|nope") is None
    assert parse_qty_filter_value("many") is None


def test_last_played_filter_value_normalizes_presets_custom_and_malformed_values():
    never = parse_last_played_filter_value("never")
    assert never is not None
    assert never.preset == "never"
    custom = parse_last_played_filter_value("custom|<=|2024-01-02")
    assert custom is not None
    assert custom.value is not None
    assert custom.value.isoformat() == "2024-01-02"
    assert parse_last_played_filter_value("custom|<=|not-a-date") is None


def test_filter_cancelled_before_start_should_not_query_databases():
    settings = MagicMock()
    settings.media_configs = []
    cancellation = QueryCancellation()
    cancellation.cancel()

    with pytest.raises(QueryCancelledError, match="Query was cancelled"):
        DbFilter(settings).filter([], cancellation=cancellation)


def test_build_query_single_and_multiple():
    db_filter = DbFilter(MagicMock())
    filters = [
        {"filter": "genre", "value": "Sci-Fi"},
        {"filter": "year", "value": "1999"},
    ]
    sql, params = db_filter.build_query(filters)
    assert "WHERE" in sql
    assert "genres" in sql
    assert "year = ?" in sql
    assert "AND" in sql
    assert "sci-fi" in params
    assert 1999 in params


@pytest.mark.parametrize(
    "filters",
    [
        [{"filter": "unsupported", "value": "text"}],
        [{"filter": "year", "value": "custom|~|2020"}],
        [{"filter": "qty played", "value": "not-a-quantity"}],
    ],
)
def test_build_query_invalid_criteria_should_be_rejected(filters):
    with pytest.raises(FilterCriteriaValidationError):
        DbFilter(MagicMock()).build_query(filters)


def test_folder_count_invalid_criteria_should_be_rejected_before_database_access():
    db_filter = DbFilter(MagicMock(media_configs=[]))

    with pytest.raises(FilterCriteriaValidationError):
        db_filter.count_filtered_media_folders(
            [{"filter": "unsupported", "value": "text"}]
        )


def test_filter_by_genre(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    db_filter = DbFilter(settings)
    results = db_filter.filter([{"filter": "genre", "value": "Action"}])

    assert len(results) == 1
    assert results[0].name == "The Matrix (1999)"


def test_filter_by_year(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    db_filter = DbFilter(settings)
    results = db_filter.filter([{"filter": "year", "value": "1972"}])

    assert len(results) == 1
    assert results[0].name == "The Godfather (1972)"


def test_filter_by_tag(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    db_filter = DbFilter(settings)
    results = db_filter.filter([{"filter": "tag", "value": "Rewatch"}])

    assert len(results) == 1
    assert results[0].name == "Inception (2010)"


def test_filter_multi_criteria_and(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    db_filter = DbFilter(settings)
    # Sci-Fi AND 1999 -> only Matrix
    results = db_filter.filter(
        [
            {"filter": "genre", "value": "Sci-Fi"},
            {"filter": "year", "value": "1999"},
        ]
    )

    assert len(results) == 1
    assert results[0].name == "The Matrix (1999)"


def test_filter_all_empty_filters(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    db_filter = DbFilter(settings)
    results = db_filter.filter([])

    assert len(results) == 3
    names = [r.name for r in results]
    assert names == [
        "Inception (2010)",
        "The Godfather (1972)",
        "The Matrix (1999)",
    ]


def test_matching_videos_should_sort_by_path_after_query(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    videos = DbFilter(settings).matching_videos([])

    assert [video["file_path"] for video in videos] == [
        "/media/movies/Inception (2010)/inception.mkv",
        "/media/movies/The Godfather (1972)/godfather.mp4",
        "/media/movies/The Matrix (1999)/matrix.mp4",
    ]


@pytest.mark.parametrize("query", ["folder_counts", "matching_videos"])
def test_media_queries_should_reuse_existing_writable_database_configuration(
    test_media_db, query
):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)
    db_filter = DbFilter(settings)

    with duckdb.connect(test_media_db.as_posix()):
        if query == "folder_counts":
            assert db_filter.count_filtered_media_folders([])
        else:
            assert len(db_filter.matching_videos([])) == 3


def test_matching_videos_should_scope_records_to_configured_root(test_media_db):
    with duckdb.connect(test_media_db.as_posix()) as connection:
        connection.execute(
            """
            INSERT INTO media_file (id, media_path, file_path, type, title)
            VALUES (4, '/media/other', '/media/other/outside.mkv', 'movie', 'Outside')
            """
        )
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    videos = DbFilter(settings).matching_videos([])

    assert len(videos) == 3
    assert all(video["file_path"].startswith("/media/movies/") for video in videos)


def test_matching_videos_should_respect_media_filter(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    videos = DbFilter(settings).matching_videos(
        [{"filter": "media", "value": "/media/movies/Inception (2010)"}]
    )

    assert [video["title"] for video in videos] == ["Inception"]


def test_matching_videos_should_apply_sql_criteria(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    videos = DbFilter(settings).matching_videos(
        [{"filter": "genre", "value": "Sci-Fi"}]
    )

    assert [video["title"] for video in videos] == ["Inception", "The Matrix"]


@pytest.mark.parametrize(
    ("sort_option", "expected_titles"),
    [
        ("default", ["Inception", "The Godfather", "The Matrix"]),
        ("a_z", ["Inception", "The Godfather", "The Matrix"]),
        ("z_a", ["The Matrix", "The Godfather", "Inception"]),
        ("last_played", ["Inception", "The Matrix", "The Godfather"]),
        ("qty_played", ["Inception", "The Matrix", "The Godfather"]),
    ],
)
def test_matching_videos_for_sort_options_should_keep_expected_order(
    test_media_db, sort_option, expected_titles
):
    with duckdb.connect(test_media_db.as_posix()) as connection:
        connection.execute(
            """
            UPDATE media_file
            SET last_played = CASE id
                    WHEN 1 THEN TIMESTAMPTZ '2023-01-01 00:00:00+00'
                    WHEN 2 THEN TIMESTAMPTZ '2024-01-01 00:00:00+00'
                    ELSE NULL
                END,
                qty_played = CASE id
                    WHEN 1 THEN 5
                    WHEN 2 THEN 5
                    ELSE 3
                END
            """
        )
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    videos = DbFilter(settings).matching_videos([], sort_option=sort_option)

    assert [video["title"] for video in videos] == expected_titles


def test_filter_stages_should_log_durations_and_result_counts(test_media_db, caplog):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)
    db_filter = DbFilter(settings)

    with caplog.at_level(logging.DEBUG, logger="MyVideoExplorer.db.filters.db_filter"):
        folders = db_filter.filter([])
        videos = db_filter.matching_videos([])

    assert len(folders) == 3
    assert len(videos) == 3
    assert "DbFilter folder SQL query:" in caplog.text
    assert "rows=3" in caplog.text
    assert "DbFilter folder filtering complete: folders=3" in caplog.text
    assert "DbFilter matching-video full-record query:" in caplog.text
    assert "records=3" in caplog.text
    assert "in_scope_records=3 videos=3" in caplog.text
    assert (
        "DbFilter matching-video Python sort: sort_option=default videos=3"
        in caplog.text
    )
    assert "elapsed_ms=" in caplog.text


def test_filter_folder_matches_immediate_folder_name_only(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    db_filter = DbFilter(settings)
    results = db_filter.filter([{"filter": "folder", "value": "Matrix"}])
    non_parent_match = db_filter.filter([{"filter": "folder", "value": "movies"}])

    assert [result.name for result in results] == ["The Matrix (1999)"]
    assert non_parent_match == []


def test_filter_media_root_is_boundary_safe_and_scopes_rows(test_media_db):
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    db_filter = DbFilter(settings)
    prefix_only = db_filter.filter([{"filter": "media", "value": ["/media/movie"]}])
    nested_root = db_filter.filter(
        [{"filter": "media", "value": ["/media/movies/The Matrix (1999)"]}]
    )

    assert prefix_only == []
    assert [result.name for result in nested_root] == ["The Matrix (1999)"]


def test_filter_deduplicates_folders_within_media_root(test_media_db):
    with duckdb.connect(test_media_db.as_posix()) as connection:
        connection.execute(
            """
            INSERT INTO media_file (id, media_path, file_path, type, year)
            VALUES
                (4, '/media/movies', '/media/movies/TV/Show/Season 1/one.mkv', 'video', 2020),
                (5, '/media/movies', '/media/movies/TV/Show/Season 1/two.mkv', 'video', 2020)
            """
        )
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    results = DbFilter(settings).filter([{"filter": "year", "value": "2020"}])

    assert [(item.full_path, item.depth, item.icon_name) for item in results] == [
        ("/media/movies/TV", 0, "fa6s.folder-open"),
        ("/media/movies/TV/Show", 1, "fa6s.folder-open"),
        ("/media/movies/TV/Show/Season 1", 2, None),
    ]


def test_filter_uses_media_icon_when_ancestor_is_also_movie_folder(test_media_db):
    with duckdb.connect(test_media_db.as_posix()) as connection:
        connection.execute(
            """
            INSERT INTO media_file (id, media_path, file_path, type, year)
            VALUES
                (6, '/media/movies', '/media/movies/TV/Show/A/episode.mkv', 'video', 2020),
                (7, '/media/movies', '/media/movies/TV/Show/Z.mkv', 'video', 2020)
            """
        )
    settings = MagicMock()
    settings.media_configs = [{"path": "/media/movies", "label": "test"}]
    settings.get_db_path.return_value = str(test_media_db)

    results = DbFilter(settings).filter([{"filter": "year", "value": "2020"}])
    show_folders = [
        item for item in results if item.full_path == "/media/movies/TV/Show"
    ]

    assert len(show_folders) == 1
    assert show_folders[0].icon_name is None
