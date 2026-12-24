from __future__ import annotations

import pytest
from PySide6.QtCore import QPersistentModelIndex, Qt
from PySide6.QtWidgets import QHeaderView

from MyVideoExplorer.widgets.simple_table.simple_table_model import SimpleTableModel
from MyVideoExplorer.widgets.simple_table.simple_table_widget import SimpleTableWidget


class TestSimpleTable:
    @pytest.fixture
    def sample_data(self):
        rows = [
            {"col1": "val1a", "col2": "val2a"},
            {"col1": "val1b", "col2": "val2b"},
        ]
        cols = ["col1", "col2"]
        headers = ["Header 1", "Header 2"]
        resize_modes = [
            QHeaderView.ResizeMode.Stretch,
            QHeaderView.ResizeMode.ResizeToContents,
        ]
        return rows, cols, headers, resize_modes

    @pytest.fixture
    def simple_table(self, qtbot, sample_data):
        rows, cols, headers, resize_modes = sample_data
        table = SimpleTableWidget(rows, cols, headers, resize_modes)
        qtbot.addWidget(table)
        return table

    def test_initialization(self, simple_table):
        assert simple_table.table is not None
        assert simple_table.model is not None
        assert simple_table.model.rowCount() == 2
        assert simple_table.model.columnCount() == 2

    @pytest.mark.parametrize(
        ("cols", "headers", "resize_modes"),
        [
            (
                ["col1"],
                ["Header 1", "Header 2"],
                [
                    QHeaderView.ResizeMode.Stretch,
                    QHeaderView.ResizeMode.ResizeToContents,
                ],
            ),
            (
                ["col1"],
                ["Header 1"],
                [
                    QHeaderView.ResizeMode.Stretch,
                    QHeaderView.ResizeMode.ResizeToContents,
                ],
            ),
            (
                ["col1", "col2"],
                ["Header 1"],
                [QHeaderView.ResizeMode.Stretch],
            ),
        ],
    )
    def test_initialization_should_reject_mismatched_column_metadata(
        self, qtbot, cols, headers, resize_modes
    ):
        with pytest.raises(ValueError, match="headers, keys, and resize modes"):
            SimpleTableWidget([], cols, headers, resize_modes)

    def test_update_rows_should_reject_mismatched_resize_modes_before_reset(
        self, simple_table
    ):
        reset_events = []
        simple_table.model.modelAboutToBeReset.connect(
            lambda: reset_events.append(True)
        )

        with pytest.raises(ValueError, match="headers, keys, and resize modes"):
            simple_table.update_rows(
                [{"col1": "new1", "col2": "new2"}],
                resize_modes=[QHeaderView.ResizeMode.Stretch],
            )

        assert reset_events == []
        assert simple_table.model.rowCount() == 2
        assert simple_table.model.data(simple_table.model.index(0, 0)) == "val1a"

    def test_update_rows_should_apply_a_valid_complete_column_schema(
        self, simple_table
    ):
        simple_table.update_rows(
            [{"new_col": "new value"}],
            headers=["New header"],
            cols=["new_col"],
            resize_modes=[QHeaderView.ResizeMode.Stretch],
        )

        assert simple_table.model.columnCount() == 1
        assert simple_table.model.data(simple_table.model.index(0, 0)) == "new value"
        assert (
            simple_table.table.horizontalHeader().sectionResizeMode(0)
            == QHeaderView.ResizeMode.Stretch
        )

    def test_update_rows(self, simple_table):
        new_rows = [{"col1": "new1", "col2": "new2"}]
        simple_table.update_rows(new_rows)
        assert simple_table.model.rowCount() == 1
        assert simple_table.model.data(simple_table.model.index(0, 0)) == "new1"

    def test_apply_theme(self, simple_table):
        simple_table.apply_theme()
        font = simple_table.table.font()
        assert font.pointSize() > 0 or font.pixelSize() > 0


def test_simple_table_sort_should_copy_rows_and_handle_mixed_values():
    rows = [
        {"value": "10"},
        {"value": 4},
        {"value": None},
        {"value": 2},
        {"value": "2"},
    ]
    model = SimpleTableModel(rows, ["Value"], ["value"])

    model.sort(0, Qt.SortOrder.AscendingOrder)

    assert [row["value"] for row in rows] == ["10", 4, None, 2, "2"]
    assert [model._rows[index]["value"] for index in range(model.rowCount())] == [
        None,
        2,
        4,
        "10",
        "2",
    ]
    model.sort(0, Qt.SortOrder.DescendingOrder)
    assert [model._rows[index]["value"] for index in range(model.rowCount())] == [
        "2",
        "10",
        4,
        2,
        None,
    ]


def test_simple_table_sort_should_preserve_persistent_row_identity():
    model = SimpleTableModel(
        [{"key": "same", "identity": "first"}, {"key": "same", "identity": "second"}],
        ["Key", "Identity"],
        ["key", "identity"],
    )
    persistent_index = QPersistentModelIndex(model.index(1, 1))

    model.sort(0, Qt.SortOrder.AscendingOrder)

    assert persistent_index.isValid()
    assert persistent_index.row() == 1
    assert model.data(persistent_index) == "second"

    model.update_rows(
        [{"key": "z", "identity": "later"}, {"key": "a", "identity": "earlier"}]
    )
    persistent_index = QPersistentModelIndex(model.index(0, 1))
    model.sort(0, Qt.SortOrder.AscendingOrder)

    assert persistent_index.row() == 1
    assert model.data(persistent_index) == "later"


def test_simple_table_sort_should_ignore_invalid_column():
    model = SimpleTableModel([{"value": "before"}], ["Value"], ["value"])

    model.sort(1, Qt.SortOrder.AscendingOrder)

    assert model.data(model.index(0, 0)) == "before"


def test_model_initialization_should_reject_mismatched_headers_and_keys():
    with pytest.raises(ValueError, match="headers and keys"):
        SimpleTableModel([], ["Header"], [])


def test_model_update_rows_should_reject_mismatched_schema_before_reset():
    model = SimpleTableModel([{"value": "before"}], ["Value"], ["value"])
    reset_events = []
    model.modelAboutToBeReset.connect(lambda: reset_events.append(True))

    with pytest.raises(ValueError, match="headers and keys"):
        model.update_rows(
            [{"value": "after"}], headers=["Value", "Extra"]
        )

    assert reset_events == []
    assert model.rowCount() == 1
    assert model.columnCount() == 1
    assert model.data(model.index(0, 0)) == "before"
