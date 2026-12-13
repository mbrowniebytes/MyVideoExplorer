"""Tests for FolderFilterTable: collect/add round-trips and widget extraction."""

from __future__ import annotations

import pytest
import pytest_asyncio  # noqa: F401  (ensure plugin presence)
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QLabel, QLineEdit, QToolButton

from MyVideoExplorer.folder_filter.folder_filter_table import FolderFilterTable
from MyVideoExplorer.utils.filtering.filter_criteria_value import (
    encode_tag_filter_value,
)
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton

qtbot = None  # set via fixture below


@pytest.fixture
def table(qtbot):
    widget = FolderFilterTable(genres=[], media_configs=[], readonly=False)
    qtbot.addWidget(widget)
    return widget


ROUND_TRIP_CASES = [
    # (filter_type, value, expected collected value)
    ("Folder", "my_movie", "my_movie"),
    ("File", "video.mkv", "video.mkv"),
    ("Title", "Star Wars", "Star Wars"),
    ("Year", "1987", "1987"),
    ("Actor", "Ford", "Ford"),
    ("Director", "Spielberg", "Spielberg"),
]


@pytest.mark.parametrize("filter_type, value, expected", ROUND_TRIP_CASES)
def test_add_then_collect_round_trip(table, filter_type, value, expected):
    table.add_filter(filter_type, value)
    assert table.collect_filters() == [{"filter": filter_type, "value": expected}]


def test_genre_round_trip_without_genres_list_is_skipped(table):
    # Empty genre combo (placeholder) collects no criterion
    table.add_filter("Genre", "")
    assert table.collect_filters() == []


def test_collect_filters_skips_group_headers_and_empty_rows(table):
    # Adding an unsupported group header type yields a row with no value widget
    # matching known types; collect must skip rows without a usable type/value.
    table.add_filter("Folder", "")
    assert table.collect_filters() == []


def test_collect_multiple_filters_preserves_order(table):
    table.add_filter("Title", "first")
    table.add_filter("Year", "1999")
    assert table.collect_filters() == [
        {"filter": "Title", "value": "first"},
        {"filter": "Year", "value": "1999"},
    ]


def test_collect_removes_placeholder_span_row(table):
    # Placeholder starts as a spanned row; the first add_filter removes it.
    assert table.columnSpan(0, 0) > 1
    table.add_filter("Title", "one")
    assert table.columnSpan(0, 0) == 1
    table.add_filter("Title", "two")
    assert table.collect_filters() == [
        {"filter": "Title", "value": "one"},
        {"filter": "Title", "value": "two"},
    ]


def test_collect_reads_last_played_widget_value(table):
    # Last Played stores its value in a dedicated widget, not the cell item;
    # collect_filters must read widget.get_value() (default preset "never").
    table.add_filter("Last Played", "never")
    from MyVideoExplorer.folder_filter.filter_last_played_widget import (
        FilterLastPlayedWidget,
    )

    widget = table.cellWidget(0, 1)
    assert isinstance(widget, FilterLastPlayedWidget)
    assert table.collect_filters() == [
        {"filter": "Last Played", "value": widget.get_value()}
    ]


def test_tag_round_trip_via_raw_role(table):
    encoded = encode_tag_filter_value(["Drama"], "all_exact")
    table.add_filter("Tag", encoded)
    assert table.collect_filters() == [{"filter": "Tag", "value": encoded}]


def test_readonly_table_uses_labels_and_has_no_remove_buttons(qtbot):
    widget = FolderFilterTable(genres=[], media_configs=[], readonly=True)
    qtbot.addWidget(widget)
    widget.add_filter("Folder", "abc")
    assert isinstance(widget.cellWidget(0, 0), QLabel)
    assert widget.cellWidget(0, 2) is None
    assert widget.collect_filters() == [{"filter": "Folder", "value": "abc"}]


def test_remove_button_deletes_row_and_restores_placeholder(table):
    table.add_filter("Title", "one")

    btn = table.cellWidget(0, 2)
    assert isinstance(btn, DelayedDeleteButton)
    assert isinstance(btn, QToolButton)
    # The button's delay is covered by DelayedDeleteButton tests; here verify
    # the table's clicked-signal handler without waiting for the default timer.
    btn.clicked.emit()
    assert table.rowCount() == 1
    assert table.collect_filters() == []
    # Placeholder span row is back
    assert table.columnSpan(0, 0) > 1


def test_case_preserved_from_filter_types(qtbot):
    table = FolderFilterTable(genres=["Drama"], media_configs=[], readonly=False)
    qtbot.addWidget(table)
    table.add_filter("GENRE", "Drama")
    filters = table.collect_filters()
    assert filters[0]["filter"] == "Genre"


def test_genre_round_trip_with_known_genre(qtbot):
    # Genre collects the casefolded combo text only when the genre exists in
    # the catalog passed to the table.
    table = FolderFilterTable(genres=["Action"], media_configs=[], readonly=False)
    qtbot.addWidget(table)
    table.add_filter("Genre", "Action")
    assert table.collect_filters() == [{"filter": "Genre", "value": "action"}]


def test_unsupported_type_still_round_trips_as_given(table):
    # Unknown types pass through casefolded; ensure collect does not crash.
    table.add_filter("Custom", "xyz")
    filters = table.collect_filters()
    assert filters[0]["filter"].casefold() == "custom"
    assert filters[0]["value"] == "xyz"


def test_add_filter_and_start_edit_creates_row_and_clears_placeholder(table, qtbot):
    # starts as placeholder span row
    assert table.columnSpan(0, 0) > 1
    table.add_filter_and_start_edit("Title")
    assert table.columnSpan(0, 0) == 1
    assert table.rowCount() == 1
    assert table.currentRow() == 0 and table.currentColumn() == 1
    # editable text item is placed and put into edit mode
    item = table.item(0, 1)
    assert item is not None
    assert item.flags() & Qt.ItemFlag.ItemIsEditable
    assert table.state() == QAbstractItemView.State.EditingState


def test_add_filter_and_start_edit_skips_non_editable_cells(table):
    table.add_filter_and_start_edit("OS")
    item = table.item(0, 1)
    assert item is not None
    assert not item.flags() & Qt.ItemFlag.ItemIsEditable
    assert table.state() != QAbstractItemView.State.EditingState


def test_commit_pending_edit_noop_when_not_editing(table):
    table.commit_pending_edit()  # must not raise
    assert table.collect_filters() == []


def test_commit_pending_edit_commits_open_editor(table, qtbot):
    table.add_filter("Title", "")
    table.setCurrentCell(0, 1)
    table.editItem(table.item(0, 1))
    editor = table.indexWidget(table.currentIndex())
    if editor is not None and isinstance(editor, QLineEdit):
        editor.setText("typed")
    table.commit_pending_edit()
    assert table.collect_filters() == [{"filter": "Title", "value": "typed"}]


def test_check_empty_state_public_wrapper(table):
    table.setRowCount(0)
    table.check_empty_state()
    assert table.columnSpan(0, 0) > 1
