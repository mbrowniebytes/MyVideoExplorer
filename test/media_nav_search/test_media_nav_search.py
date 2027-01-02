from __future__ import annotations

import threading
import time
from datetime import date
from shutil import copyfile
from types import SimpleNamespace

import duckdb
import pytest
from PySide6.QtCore import QDate, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QToolButton, QWidget

from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_snowflake_id import SnowflakeIdGenerator
from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_nav_search import media_nav_search as media_nav_search_module
from MyVideoExplorer.media_nav_search.media_nav_search import MediaNavSearch
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    COMPARISON_OPERATORS,
    DATE_OPERATORS,
    QTY_OPERATORS,
    MediaNavSearchCriteria,
    media_nav_search_criteria_as_filters,
)
from MyVideoExplorer.media_nav_search.media_nav_search_options_dialog import (
    MediaNavSearchOptionsDialog,
)
from MyVideoExplorer.media_nav_search.media_nav_search_widget import (
    MediaNavSearchWidget,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton


class _SearchSettings:
    def __init__(self, database_paths: list[str]) -> None:
        self.media_configs = [
            {"db_path": path, "path": "C:/Movies"} for path in database_paths
        ]

    def db_enabled(self) -> bool:
        return bool(self.media_configs)

    @staticmethod
    def get_db_path(config: dict) -> str:
        return config["db_path"]


@pytest.fixture(scope="module")
def media_db_template(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("media_nav_search") / "media.duckdb"
    DbMigrations(str(db_path)).run_migrations()
    rows = [
        (
            "C:/Movies/Alpha/Alpha Film.mkv",
            "The Alpha Film",
            2001,
            ["A. Director"],
            ["A. Actor"],
            ["Drama"],
            ["Watched", "Favorite"],
            5,
            date(2024, 1, 15),
        ),
        (
            "C:/Movies/Beta/Beta Film.mkv",
            "Beta Story",
            2010,
            ["B. Director"],
            ["B. Actor"],
            ["Comedy"],
            ["Favorite"],
            2,
            date(2022, 5, 10),
        ),
    ]
    with duckdb.connect(str(db_path)) as connection:
        gen = SnowflakeIdGenerator()
        for (
            file_path,
            title,
            year,
            directors,
            actors,
            tags,
            user_tags,
            qty_played,
            last_played,
        ) in rows:
            connection.execute(
                """
                INSERT INTO media_file (
                    id, media_path, file_path, type, title, year, directors, actors,
                    tags, user_tags, qty_played, last_played
                ) VALUES (?, ?, ?, 'video', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    gen.generate(),
                    "C:/Movies",
                    file_path,
                    title,
                    year,
                    directors,
                    actors,
                    tags,
                    user_tags,
                    qty_played,
                    last_played,
                ),
            )
    return db_path


@pytest.fixture
def media_db(media_db_template, tmp_path):
    db_path = tmp_path / "media.duckdb"
    copyfile(media_db_template, db_path)
    return db_path


def _search(media_db) -> MediaNavSearch:
    return MediaNavSearch(_SearchSettings([str(media_db)]))


def test_search_ands_all_enabled_text_fields(media_db):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="alpha",
            name_field="movie_name",
            secondary_field="director",
            secondary_query="director",
        )
    )

    assert [(item.name, item.full_path) for item in results] == [
        ("Alpha", "C:/Movies/Alpha")
    ]

    no_match = _search(media_db).search(
        MediaNavSearchCriteria(
            query="alpha",
            name_field="movie_name",
            secondary_field="actor",
            secondary_query="b. actor",
        )
    )
    assert no_match == []


def test_matching_file_paths_uses_the_same_criteria_as_folder_search(media_db):
    criteria = MediaNavSearchCriteria(query="alpha", name_field="movie_name")

    assert _search(media_db).matching_file_paths(criteria) == {
        "C:/Movies/Alpha/Alpha Film.mkv"
    }


def test_media_search_should_reuse_writable_database_configuration(media_db):
    criteria = MediaNavSearchCriteria(query="alpha", name_field="movie_name")

    with duckdb.connect(str(media_db)):
        assert _search(media_db).search(criteria)


def test_matching_file_paths_fetches_rows_in_bounded_batches(media_db, monkeypatch):
    with duckdb.connect(str(media_db)) as connection:
        generator = SnowflakeIdGenerator()
        connection.executemany(
            """
            INSERT INTO media_file (id, media_path, file_path, type, title)
            VALUES (?, 'C:/Movies', ?, 'video', ?)
            """,
            [
                (
                    generator.generate(),
                    f"C:/Movies/Batch/Movie {index:03d}.mkv",
                    f"Batch Movie {index:03d}",
                )
                for index in range(3)
            ],
        )

    fetchmany_calls = 0
    original_connect = duckdb.connect

    class _CursorProxy:
        def __init__(self, cursor):
            self.cursor = cursor

        def fetchmany(self, size):
            nonlocal fetchmany_calls
            fetchmany_calls += 1
            return self.cursor.fetchmany(size)

        def fetchall(self):
            raise AssertionError("Search should not materialize rows with fetchall")

    class _ConnectionProxy:
        def __init__(self, connection):
            self.connection = connection

        def __enter__(self):
            self.connection.__enter__()
            return self

        def __exit__(self, *args):
            return self.connection.__exit__(*args)

        def execute(self, query, parameters=()):
            return _CursorProxy(self.connection.execute(query, parameters))

        def close(self):
            self.connection.close()

    search = _search(media_db)
    monkeypatch.setattr(
        search.db_service,
        "open",
        lambda path: _ConnectionProxy(original_connect(path)),
    )
    monkeypatch.setattr(media_nav_search_module, "_QUERY_FETCH_BATCH_SIZE", 1)

    paths = search.matching_file_paths(MediaNavSearchCriteria(query=""))

    assert len(paths) == 5
    assert fetchmany_calls >= 6


@pytest.mark.parametrize(
    ("name_field", "query"),
    [
        ("folder_name", "alpha"),
        ("file_name", "alpha film"),
        ("movie_name", "alpha film"),
    ],
)
def test_search_name_text_fields(media_db, name_field, query):
    results = _search(media_db).search(
        MediaNavSearchCriteria(query=query, name_field=name_field)
    )
    assert [item.name for item in results] == ["Alpha"]


def test_search_returns_ancestor_folders_below_media_root(media_db):
    with duckdb.connect(str(media_db)) as connection:
        connection.execute(
            """
            INSERT INTO media_file (id, media_path, file_path, type, title)
            VALUES (
                1,
                'C:/Movies',
                'C:/Movies/TV/Show/Season 1/episode.mkv',
                'video',
                'Nested Series'
            )
            """
        )

    results = _search(media_db).search(
        MediaNavSearchCriteria(query="nested", name_field="movie_name")
    )

    assert [(item.full_path, item.depth) for item in results] == [
        ("C:/Movies/TV", 0),
        ("C:/Movies/TV/Show", 1),
        ("C:/Movies/TV/Show/Season 1", 2),
    ]
    assert [item.icon_name for item in results] == [
        "fa6s.folder-open",
        "fa6s.folder-open",
        None,
    ]


def test_search_deduplicates_ancestor_folders_within_media_root(media_db):
    with duckdb.connect(str(media_db)) as connection:
        connection.execute(
            """
            INSERT INTO media_file (id, media_path, file_path, type, title)
            VALUES
                (2, 'C:/Movies', 'C:/Movies/TV/Show/Season 1/one.mkv', 'video', 'First'),
                (3, 'C:/Movies', 'C:/Movies/TV/Show/Season 1/two.mkv', 'video', 'Second')
            """
        )

    results = _search(media_db).search(
        MediaNavSearchCriteria(query="", fields=frozenset())
    )

    assert [item.full_path for item in results].count("C:/Movies/TV") == 1
    assert [item.full_path for item in results].count("C:/Movies/TV/Show") == 1
    assert [item.full_path for item in results].count("C:/Movies/TV/Show/Season 1") == 1


def test_search_uses_media_icon_when_ancestor_is_also_movie_folder(media_db):
    with duckdb.connect(str(media_db)) as connection:
        connection.execute(
            """
            INSERT INTO media_file (id, media_path, file_path, type, title)
            VALUES
                (
                    4,
                    'C:/Movies',
                    'C:/Movies/TV/Show/A/episode.mkv',
                    'video',
                    'Match Nested'
                ),
                (
                    5,
                    'C:/Movies',
                    'C:/Movies/TV/Show/Z.mkv',
                    'video',
                    'Match Direct'
                )
            """
        )

    results = _search(media_db).search(
        MediaNavSearchCriteria(query="match", name_field="movie_name")
    )
    show_folders = [item for item in results if item.full_path == "C:/Movies/TV/Show"]

    assert len(show_folders) == 1
    assert show_folders[0].icon_name is None


@pytest.mark.parametrize(
    ("field", "query"),
    [("director", "a. director"), ("actor", "a. actor")],
)
def test_search_person_fields(media_db, field, query):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            secondary_field=field,
            secondary_query=query,
        )
    )
    assert [item.name for item in results] == ["Alpha"]


def test_search_year_and_other_criteria_are_anded(media_db):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"year"}),
            year=2001,
        )
    )
    assert [item.name for item in results] == ["Alpha"]

    results_after_year = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"year"}),
            year=2005,
            year_operator="<",
        )
    )
    assert [item.name for item in results_after_year] == ["Alpha"]

    no_match = _search(media_db).search(
        MediaNavSearchCriteria(
            query="alpha",
            name_field="movie_name",
            fields=frozenset({"year"}),
            year=2010,
        )
    )
    assert no_match == []


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("=", 2001, ["Alpha"]),
        ("!=", 2001, ["Beta"]),
        (">", 2001, ["Beta"]),
        (">=", 2001, ["Alpha", "Beta"]),
        ("<", 2010, ["Alpha"]),
        ("<=", 2001, ["Alpha"]),
    ],
)
def test_year_comparison_operators(media_db, operator, value, expected):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"year"}),
            year=value,
            year_operator=operator,
        )
    )
    assert [item.name for item in results] == expected


def test_search_dialog_comparison_controls_share_one_operator_mapping(qtbot):
    dialog = MediaNavSearchOptionsDialog()
    qtbot.addWidget(dialog)

    expected_operators = list(COMPARISON_OPERATORS)
    for combo in (dialog.year_operator, dialog.qty_operator, dialog.date_operator):
        assert [combo.itemText(index) for index in range(combo.count())] == (
            expected_operators
        )
    assert QTY_OPERATORS is COMPARISON_OPERATORS
    assert DATE_OPERATORS is COMPARISON_OPERATORS


def test_search_only_uses_selected_person_radio(media_db):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            secondary_field="actor",
            secondary_query="a. actor",
        )
    )
    assert [item.name for item in results] == ["Alpha"]


def test_search_ands_selected_tags_qty_and_date(media_db):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"tags", "qty_played", "last_played"}),
            tags=("Drama", "Watched"),
            qty_operator=">=",
            qty_value=5,
            date_operator=">=",
            date_start="2024-01-01",
        )
    )
    assert [item.name for item in results] == ["Alpha"]

    missing_tag = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"tags"}),
            tags=("Drama", "Comedy"),
        )
    )
    assert missing_tag == []


def test_search_spans_databases_and_deduplicates_folders_per_root(media_db, tmp_path):
    duplicate_db = tmp_path / "duplicate.duckdb"
    copyfile(media_db, duplicate_db)
    service = MediaNavSearch(
        _SearchSettings([str(media_db), str(duplicate_db), str(media_db)])
    )
    criteria = MediaNavSearchCriteria(query="alpha", name_field="folder_name")

    results = service.search(criteria)
    assert [item.full_path for item in results] == ["C:/Movies/Alpha"]
    assert service.matching_file_paths(criteria) == {"C:/Movies/Alpha/Alpha Film.mkv"}


def test_search_combines_results_from_multiple_media_roots(media_db, tmp_path):
    second_db = tmp_path / "second_media.duckdb"
    copyfile(media_db, second_db)
    with duckdb.connect(str(second_db)) as connection:
        connection.execute(
            """
            UPDATE media_file
            SET media_path = 'D:/Movies',
                file_path = replace(file_path, 'C:/Movies', 'D:/Movies')
            """
        )

    settings = _SearchSettings([str(media_db), str(second_db)])
    settings.media_configs[1]["path"] = "D:/Movies"
    service = MediaNavSearch(settings)
    criteria = MediaNavSearchCriteria(query="alpha", name_field="movie_name")
    results = service.search(criteria)

    assert [item.full_path for item in results] == [
        "C:/Movies/Alpha",
        "D:/Movies/Alpha",
    ]
    assert service.matching_file_paths(criteria) == {
        "C:/Movies/Alpha/Alpha Film.mkv",
        "D:/Movies/Alpha/Alpha Film.mkv",
    }


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("=", 5, ["Alpha"]),
        ("!=", 5, ["Beta"]),
        (">", 2, ["Alpha"]),
        (">=", 5, ["Alpha"]),
        ("<", 5, ["Beta"]),
        ("<=", 2, ["Beta"]),
    ],
)
def test_qty_comparison_operators(media_db, operator, value, expected):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"qty_played"}),
            qty_operator=operator,
            qty_value=value,
        )
    )
    assert [item.name for item in results] == expected


def test_date_operator_uses_one_comparison_date(media_db):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"last_played"}),
            date_operator=">=",
            date_start="2023-01-01",
        )
    )
    assert [item.name for item in results] == ["Alpha"]


def test_search_rejects_missing_criteria_and_disabled_database():
    assert not MediaNavSearchCriteria(query="", fields=frozenset()).has_criteria

    with pytest.raises(RuntimeError, match="enabled, configured"):
        MediaNavSearch(_SearchSettings([])).search(
            MediaNavSearchCriteria(query="something", name_field="movie_name")
        )


def test_search_criteria_normalizes_empty_tags_and_rejects_invalid_dates():
    criteria = MediaNavSearchCriteria(
        query="",
        fields=frozenset({"tags"}),
        tags=("  ", "Drama", "Drama"),
    )

    assert criteria.tags == ("Drama",)
    assert criteria.has_criteria
    assert not MediaNavSearchCriteria(
        query="", fields=frozenset({"tags"}), tags=("  ",)
    ).has_criteria
    with pytest.raises(ValueError, match="valid Date Last Played"):
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"last_played"}),
            date_operator="=",
            date_start="2024-02-31",
        )


def test_search_filter_conversion_preserves_search_query_and_exact_tag_semantics():
    filters = media_nav_search_criteria_as_filters(
        MediaNavSearchCriteria(
            query="  alpha  ",
            fields=frozenset({"tags"}),
            tags=("Drama", "Rock, Paper"),
            name_field="folder_name",
        )
    )

    assert filters == [
        {"filter": "Folder", "value": "alpha"},
        {
            "filter": "Tag",
            "value": {
                "version": 1,
                "tags": ["Drama", "Rock, Paper"],
                "match": "all_exact",
            },
        },
    ]


def test_db_filter_matches_every_exact_search_tag(media_db):
    db_filter = DbFilter(_SearchSettings([str(media_db)]))
    sql, parameters = db_filter.build_query(
        [
            {
                "filter": "Tag",
                "value": {
                    "version": 1,
                    "tags": ["Drama", "Favorite"],
                    "match": "all_exact",
                },
            }
        ]
    )

    with duckdb.connect(str(media_db), read_only=True) as connection:
        results = connection.execute(sql, parameters).fetchall()

    assert results == [("C:/Movies/Alpha/Alpha Film.mkv",)]


def test_db_filter_should_keep_tag_rows_alternatives_across_match_modes(media_db):
    db_filter = DbFilter(_SearchSettings([str(media_db)]))
    sql, parameters = db_filter.build_query(
        [
            {
                "filter": "Tag",
                "value": {
                    "version": 1,
                    "tags": ["Drama", "Favorite"],
                    "match": "all_exact",
                },
            },
            {"filter": "Tag", "value": "Comedy"},
        ]
    )

    with duckdb.connect(str(media_db), read_only=True) as connection:
        results = connection.execute(sql, parameters).fetchall()

    assert results == [
        ("C:/Movies/Alpha/Alpha Film.mkv",),
        ("C:/Movies/Beta/Beta Film.mkv",),
    ]


def test_search_and_saved_filter_should_return_same_exact_tag_folders(media_db):
    settings = _SearchSettings([str(media_db)])

    def search_paths_for(
        criteria: MediaNavSearchCriteria,
    ) -> tuple[list[str], list[str]]:
        quick_search_paths = [
            item.full_path for item in MediaNavSearch(settings).search(criteria)
        ]
        saved_filter_paths = [
            item.full_path
            for item in DbFilter(settings).filter(
                media_nav_search_criteria_as_filters(criteria),
                selected_folders=["C:/Movies"],
            )
        ]
        return quick_search_paths, saved_filter_paths

    exact_criteria = MediaNavSearchCriteria(
        query="",
        fields=frozenset({"tags"}),
        tags=("Drama", "Favorite"),
    )
    assert search_paths_for(exact_criteria) == (
        ["C:/Movies/Alpha"],
        ["C:/Movies/Alpha"],
    )

    substring_collision_criteria = MediaNavSearchCriteria(
        query="",
        fields=frozenset({"tags"}),
        tags=("Drama", "Favor"),
    )
    assert search_paths_for(substring_collision_criteria) == ([], [])


def test_search_with_missing_configured_database_should_not_return_partial_results(
    media_db,
):
    settings = _SearchSettings(
        [str(media_db), str(media_db.with_name("missing.duckdb"))]
    )

    with pytest.raises(RuntimeError, match="missing.duckdb"):
        MediaNavSearch(settings).search(
            MediaNavSearchCriteria(query="alpha", name_field="movie_name")
        )

    missing_db = media_db.with_name("missing.duckdb")
    copyfile(media_db, missing_db)
    assert MediaNavSearch(settings).search(
        MediaNavSearchCriteria(query="alpha", name_field="movie_name")
    )


def test_search_with_all_configured_databases_missing_should_report_unavailable_source(
    tmp_path,
):
    missing_paths = [
        str(tmp_path / "missing-one.duckdb"),
        str(tmp_path / "missing-two.duckdb"),
    ]

    with pytest.raises(RuntimeError, match="missing-one.duckdb"):
        MediaNavSearch(_SearchSettings(missing_paths)).search(
            MediaNavSearchCriteria(query="alpha", name_field="movie_name")
        )


@pytest.mark.parametrize(
    ("operator", "start", "expected"),
    [
        ("=", "2024-01-15", ["Alpha"]),
        ("!=", "2024-01-15", ["Beta"]),
        (">", "2022-05-10", ["Alpha"]),
        (">=", "2022-05-10", ["Alpha", "Beta"]),
        ("<", "2024-01-15", ["Beta"]),
        ("<=", "2022-05-10", ["Beta"]),
    ],
)
def test_date_comparison_operators(media_db, operator, start, expected):
    results = _search(media_db).search(
        MediaNavSearchCriteria(
            query="",
            fields=frozenset({"last_played"}),
            date_operator=operator,
            date_start=start,
        )
    )
    assert [item.name for item in results] == expected


def test_search_widget_defaults_submit_and_clear(qtbot):
    settings = _WidgetSettings()
    widget = MediaNavSearchWidget(settings)
    qtbot.addWidget(widget)

    assert widget.media_nav_search_box.objectName() == "media_nav_search_box"
    assert widget.options_dialog.selected_name_field() == "movie_name"

    widget.media_nav_search_box.setText("Alpha")
    widget.add_selected_tag("Drama")
    widget.options_dialog.qty_checkbox.setChecked(True)
    widget.options_dialog.qty_value.setValue(8)

    with qtbot.waitSignal(widget.search_requested) as blocker:
        widget.search_button.click()
    criteria = blocker.args[0]
    assert criteria.query == "Alpha"
    assert criteria.tags == ("Drama",)
    assert criteria.qty_value == 8
    assert criteria.fields == frozenset({"tags", "qty_played"})

    with qtbot.waitSignal(widget.search_requested) as enter_blocker:
        qtbot.keyClick(widget.media_nav_search_box, Qt.Key.Key_Return)
    assert enter_blocker.args[0].query == "Alpha"

    with qtbot.waitSignal(widget.clear_search_requested):
        widget.clear_search_button.click()
    assert widget.media_nav_search_box.text() == ""
    assert widget._selected_tags == []
    assert widget.options_dialog.qty_value.value() == -1
    assert widget.options_dialog.qty_checkbox.isChecked()
    assert widget.options_dialog.tags_checkbox.isChecked()
    assert widget.options_dialog.date_start.date() == QDate.currentDate()
    assert not widget.options_dialog.date_checkbox.isChecked()


def test_create_filter_should_include_parent_query_and_exact_tags(qtbot):
    widget = MediaNavSearchWidget(_WidgetSettings())
    qtbot.addWidget(widget)
    widget.media_nav_search_box.setText("Alpha")
    widget.add_selected_tag("Drama")

    with qtbot.waitSignal(widget.create_filter_requested) as blocker:
        widget.options_dialog._on_create_filter()

    assert blocker.args[0] == [
        {"filter": "Title", "value": "Alpha"},
        {
            "filter": "Tag",
            "value": {
                "version": 1,
                "tags": ["Drama"],
                "match": "all_exact",
            },
        },
    ]


def test_options_radio_groups_year_options_and_placeholder(qtbot):
    widget = MediaNavSearchWidget(_WidgetSettings())
    qtbot.addWidget(widget)
    options = widget.options_dialog

    assert options.selected_name_field() == "movie_name"
    assert list(options.name_radios) == ["movie_name", "folder_name", "file_name"]
    assert list(options.person_radios) == ["actor", "director"]
    assert options.name_group.exclusive()
    assert options.person_group.exclusive()
    assert options.person_inputs["director"].objectName() == "search_director_query"
    assert options.person_inputs["actor"].objectName() == "search_actor_query"
    assert widget.media_nav_search_box.placeholderText() == "Search movie name"

    options.name_radios["folder_name"].setChecked(True)
    assert options.selected_name_field() == "folder_name"
    assert widget.media_nav_search_box.placeholderText() == "Search folder name"

    years = [
        options.year_combo.itemData(index)
        for index in range(1, options.year_combo.count())
    ]
    this_year = QDate.currentDate().year()
    assert years == list(range(this_year, 1899, -1))
    assert [
        options.qty_operator.itemText(i) for i in range(options.qty_operator.count())
    ] == [
        "=",
        "!=",
        ">",
        ">=",
        "<",
        "<=",
    ]
    assert [
        options.year_operator.itemText(i) for i in range(options.year_operator.count())
    ] == ["=", "!=", ">", ">=", "<", "<="]
    assert options.qty_operator.width() < 70
    assert options.year_operator.width() < 70
    assert "QRadioButton::indicator:checked" in options.styleSheet()
    assert options.date_operator.findText("Between") == -1
    assert options.year_combo.itemText(0) == "- Any -"
    assert options.date_start.date() == QDate.currentDate()
    assert options.qty_value.width() >= (
        options.qty_value.fontMetrics().horizontalAdvance("00000") + 72
    )
    assert options.date_start.minimumWidth() >= (
        options.date_start.fontMetrics().horizontalAdvance("YYYY-MM-DD") + 48
    )
    assert (
        options.year_combo.itemData(0, Qt.ItemDataRole.TextAlignmentRole)
        == Qt.AlignmentFlag.AlignLeft
    )
    assert options.qty_value.lineEdit().alignment() == Qt.AlignmentFlag.AlignLeft
    assert options.date_start.lineEdit().alignment() == Qt.AlignmentFlag.AlignLeft
    assert (
        options.year_combo.width()
        <= max(
            options.year_combo.fontMetrics().horizontalAdvance(str(this_year)),
            options.year_combo.fontMetrics().horizontalAdvance("- Any -"),
        )
        + 60
    )
    assert options.name_radios["movie_name"].parentWidget() is options
    options.qty_value.setValue(12345)
    assert options.qty_value.lineEdit().text() == "12345"


def test_search_field_surfaces_use_injected_labels(qtbot):
    lang = LangEn()
    media_search = lang.ui.media_nav_search
    media_search.search_field_labels = {
        "movie_name": "Película",
        "folder_name": "Carpeta",
        "file_name": "Archivo",
        "actor": "Actriz",
        "director": "Realizador",
    }
    media_search.search_placeholder_dynamic = "Buscar {field}"
    media_search.search_person_placeholder = "Buscar {label}"
    widget = MediaNavSearchWidget(_WidgetSettings(), lang=lang)
    qtbot.addWidget(widget)
    options = widget.options_dialog

    assert widget.media_nav_search_box.placeholderText() == "Buscar película"
    assert [radio.text() for radio in options.name_radios.values()] == [
        "Película",
        "Carpeta",
        "Archivo",
    ]
    assert [radio.text() for radio in options.person_radios.values()] == [
        "Actriz",
        "Realizador",
    ]
    assert options.person_inputs["actor"].placeholderText() == "Buscar actriz"

    options.name_radios["folder_name"].setChecked(True)
    options.person_radios["actor"].setChecked(True)
    options.person_inputs["actor"].setText("Alicia")

    assert widget.media_nav_search_box.placeholderText() == "Buscar carpeta"
    chip_item = widget.criteria_summary.flow_layout.itemAt(0)
    assert chip_item is not None
    chip = chip_item.widget()
    assert isinstance(chip, QToolButton)
    assert chip.text() == "Actriz: Alicia"

    with qtbot.waitSignal(widget.search_requested) as blocker:
        widget.search_button.click()
    criteria = blocker.args[0]
    assert criteria.name_field == "folder_name"
    assert criteria.secondary_field == "actor"


def test_tags_are_visible_in_dialog_and_summary_and_removable(qtbot):
    widget = MediaNavSearchWidget(_WidgetSettings())
    qtbot.addWidget(widget)

    widget.add_selected_tag("Drama")
    assert widget.options_dialog.tags_checkbox.isChecked()
    assert widget.options_dialog.selected_tags_container.flow_layout.count() == 1
    assert widget.criteria_summary.flow_layout.count() == 1
    assert widget.criteria_summary.heightForWidth(200) > 0

    dialog_chip_item = widget.options_dialog.selected_tags_container.flow_layout.itemAt(
        0
    )
    assert dialog_chip_item is not None
    dialog_chip = dialog_chip_item.widget()
    # Tag chips are QWidget containers with label + X button, not DelayedDeleteButton
    assert isinstance(dialog_chip, QWidget)
    assert not isinstance(dialog_chip, DelayedDeleteButton)
    # Find the X button inside the chip widget and click it
    x_button = dialog_chip.findChild(QToolButton)
    assert x_button is not None
    x_button.click()

    assert widget._selected_tags == []
    assert widget.options_dialog.selected_tags_container.flow_layout.count() == 0
    assert widget.criteria_summary.flow_layout.count() == 0


@pytest.mark.parametrize(
    ("replace_selected_tags", "clear_query", "expected_query", "expected_tags"),
    [
        (True, True, "", ("New",)),
        (False, False, "Existing search", ("Existing", "New")),
    ],
)
def test_search_for_tag_should_preserve_explicit_criteria_behavior(
    qtbot, replace_selected_tags, clear_query, expected_query, expected_tags
):
    widget = MediaNavSearchWidget(_WidgetSettings())
    qtbot.addWidget(widget)
    widget.media_nav_search_box.setText("Existing search")
    widget.options_dialog.person_inputs["director"].setText("A. Director")
    widget.options_dialog.year_checkbox.setChecked(True)
    widget.options_dialog.year_combo.setCurrentIndex(1)
    widget.add_selected_tag("Existing")

    with qtbot.waitSignal(widget.search_requested) as blocker:
        widget.search_for_tag(
            "New",
            replace_selected_tags=replace_selected_tags,
            clear_query=clear_query,
        )

    criteria = blocker.args[0]
    assert criteria.query == expected_query
    assert criteria.tags == expected_tags
    assert criteria.secondary_query == "A. Director"
    assert criteria.year == widget.options_dialog.year_combo.currentData()


def test_tag_criteria_chip_uses_configured_tag_color(qtbot):
    settings = _WidgetSettings()
    settings.settings_data_model.tags = [{"tag": "Drama", "color": "#12ab34"}]
    widget = MediaNavSearchWidget(settings)
    qtbot.addWidget(widget)

    widget.add_selected_tag("Drama")

    chip_item = widget.criteria_summary.flow_layout.itemAt(0)
    assert chip_item is not None
    chip = chip_item.widget()
    assert isinstance(chip, QWidget)
    assert "background-color: #12ab34" in chip.styleSheet()


def test_tag_color_mapping_filters_malformed_catalog_entries(qtbot):
    settings = SimpleNamespace(
        settings_data_model=SimpleNamespace(
            tags=[
                None,
                {},
                {"tag": "Drama", "color": "#12ab34"},
                {"tag": "Fallback"},
            ]
        ),
        tag_store=None,
    )
    widget = MediaNavSearchWidget(settings)
    qtbot.addWidget(widget)

    assert widget._tag_colors() == {
        "drama": "#12ab34",
        "fallback": "#808080",
    }


def test_active_filter_chips_expand_to_fit(qtbot, monkeypatch):
    monkeypatch.setattr(DelayedDeleteButton, "DEFAULT_UNLOCK_DELAY_MS", 10)
    widget = MediaNavSearchWidget(_WidgetSettings())
    qtbot.addWidget(widget)
    options = widget.options_dialog
    options.person_inputs["director"].setText("A. Director")
    options.year_checkbox.setChecked(True)
    options.year_combo.setCurrentIndex(1)
    options.qty_checkbox.setChecked(True)
    options.qty_value.setValue(4)
    options.date_checkbox.setChecked(True)
    options.date_start.setDate(QDate(2024, 1, 1))
    widget.add_selected_tag("Drama")
    widget.add_selected_tag("Favorite")

    assert widget.criteria_summary.flow_layout.count() == 6
    assert widget.criteria_summary.heightForWidth(
        180
    ) > widget.criteria_summary.heightForWidth(1200)

    # Item at index 1 is the Year chip (DelayedDeleteButton); tags are at index 2-3
    summary_item = widget.criteria_summary.flow_layout.itemAt(1)
    assert summary_item is not None
    summary_chip = summary_item.widget()
    assert isinstance(summary_chip, QToolButton)
    assert isinstance(summary_chip, DelayedDeleteButton)
    summary_chip._unlock()
    summary_chip.click()
    assert options.year_combo.currentData() is None
    assert widget.criteria_summary.flow_layout.count() == 5


def test_empty_search_restores_all_and_blank_query_keeps_active_filters(qtbot):
    widget = MediaNavSearchWidget(_WidgetSettings())
    qtbot.addWidget(widget)

    with qtbot.waitSignal(widget.clear_search_requested):
        widget.search_button.click()

    widget.options_dialog.person_inputs["director"].setText("A. Director")
    with qtbot.waitSignal(widget.search_requested) as blocker:
        widget.search_button.click()
    criteria = blocker.args[0]
    assert criteria.query == ""
    assert criteria.secondary_field == "director"
    assert criteria.secondary_query == "A. Director"

    widget.options_dialog.person_radios["actor"].setChecked(True)
    widget.options_dialog.person_inputs["actor"].setText("A. Actor")
    with qtbot.waitSignal(widget.search_requested) as actor_blocker:
        widget.search_button.click()
    actor_criteria = actor_blocker.args[0]
    assert actor_criteria.secondary_field == "actor"
    assert actor_criteria.secondary_query == "A. Actor"


class _WidgetSettings:
    settings_data_model = SimpleNamespace(tags=[{"tag": "Drama", "color": "#ff0000"}])
    tag_store = None


class _TagCountSettings(QObject):
    tag_counts_changed = Signal()

    def __init__(self, tag_store):
        super().__init__()
        self.settings_data_model = SimpleNamespace(tags=[])
        self.tag_store = tag_store


def test_initial_tag_counts_load_off_the_gui_thread(qtbot):
    main_thread = threading.get_ident()
    started = threading.Event()
    finished = threading.Event()
    worker_threads: list[int] = []

    class _SlowTagStore:
        @staticmethod
        def list_tags():
            return [{"tag": "Drama", "color": "#ff0000"}]

        def get_tag_counts(self):
            worker_threads.append(threading.get_ident())
            started.set()
            time.sleep(0.15)
            finished.set()
            return {"drama": 7}

    settings = _TagCountSettings(_SlowTagStore())
    widget = MediaNavSearchWidget(settings)
    qtbot.addWidget(widget)
    heartbeat: list[bool] = []
    timer = QTimer(widget)
    timer.timeout.connect(lambda: heartbeat.append(True))
    timer.start(5)

    assert started.wait(timeout=1)
    assert not finished.is_set()
    assert widget.options_dialog._tag_counts == {}
    qtbot.waitUntil(finished.is_set, timeout=1000)
    qtbot.waitUntil(
        lambda: widget.options_dialog._tag_counts == {"drama": 7}, timeout=1000
    )

    assert worker_threads and worker_threads[0] != main_thread
    assert heartbeat


def test_stale_tag_count_result_is_replaced_after_invalidation(qtbot):
    first_started = threading.Event()
    release_first = threading.Event()
    calls = 0

    class _ChangingTagStore:
        @staticmethod
        def list_tags():
            return [{"tag": "Drama", "color": "#ff0000"}]

        def get_tag_counts(self):
            nonlocal calls
            calls += 1
            if calls == 1:
                first_started.set()
                release_first.wait(timeout=1)
                return {"drama": 1}
            return {"drama": 2}

    settings = _TagCountSettings(_ChangingTagStore())
    widget = MediaNavSearchWidget(settings)
    qtbot.addWidget(widget)

    assert first_started.wait(timeout=1)
    settings.tag_counts_changed.emit()
    release_first.set()

    qtbot.waitUntil(
        lambda: calls == 2 and widget.options_dialog._tag_counts == {"drama": 2},
        timeout=1000,
    )
    assert widget._tag_counts_snapshot == {"drama": 2}


def test_options_dialog_refreshes_theme_without_losing_search_state(qtbot, monkeypatch):
    dialog = MediaNavSearchOptionsDialog()
    qtbot.addWidget(dialog)
    dialog.name_radios["folder_name"].setChecked(True)
    dialog.person_radios["director"].setChecked(True)
    dialog.person_inputs["director"].setText("A. Director")
    dialog.set_tag_colors({"drama": "#13579b"})
    dialog.set_selected_tags(["Drama"])

    previous_item = dialog.selected_tags_container.flow_layout.itemAt(0)
    assert previous_item is not None
    previous_chip = previous_item.widget()
    assert previous_chip is not None
    previous_close_button = previous_chip.findChild(QToolButton)
    assert previous_close_button is not None
    previous_close_style = previous_close_button.styleSheet()

    selected_text_color = "#ab12cd"
    selected_color = "#12ab34"
    monkeypatch.setattr(
        APP_THEME.config, "color_interaction_selected_text", selected_text_color
    )
    monkeypatch.setattr(APP_THEME.config, "color_interaction_selected", selected_color)
    criteria_changes: list[None] = []
    dialog.criteria_changed.connect(lambda: criteria_changes.append(None))

    APP_THEME.refresh_theme(dialog)

    assert (
        f"QRadioButton:checked {{\n                color: {selected_text_color};"
        in dialog.styleSheet()
    )
    assert f"background-color: {selected_color};" in dialog.styleSheet()
    assert dialog.selected_name_field() == "folder_name"
    assert dialog.selected_person_field() == "director"
    assert dialog.person_inputs["director"].text() == "A. Director"
    assert dialog.selected_tags == ["Drama"]
    assert criteria_changes == []

    refreshed_item = dialog.selected_tags_container.flow_layout.itemAt(0)
    assert refreshed_item is not None
    refreshed_chip = refreshed_item.widget()
    assert refreshed_chip is not None
    assert refreshed_chip.styleSheet() == previous_chip.styleSheet()
    refreshed_close_button = refreshed_chip.findChild(QToolButton)
    assert refreshed_close_button is not None
    assert refreshed_close_button.styleSheet() == previous_close_style
