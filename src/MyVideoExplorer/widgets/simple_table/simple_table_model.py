from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt

_logger = logging.getLogger(__name__)


class SimpleTableModel(QAbstractTableModel):
    """A flexible table model for displaying data tables"""

    def __init__(
        self, rows: list[dict[str, Any]], headers: list[str], cols: list[str]
    ) -> None:
        super().__init__()
        self._validate_column_schema(headers, cols)
        self._rows: list[dict[str, Any]] = deepcopy(rows)
        self._headers = list(headers)  # human-readable column labels
        self._cols = list(cols)  # keys to access dict values

    @staticmethod
    def _validate_column_schema(headers: list[str], cols: list[str]) -> None:
        if len(headers) != len(cols):
            raise ValueError("Column headers and keys must have matching lengths.")

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._headers)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = 0) -> Any:
        if not index.isValid():
            return None

        row = index.row()
        col = index.column()
        key = self._cols[col]
        value = self._rows[row].get(key)

        # Qt roles
        if role == Qt.ItemDataRole.DisplayRole:
            return str(value) if value is not None else ""

        if role == Qt.ItemDataRole.TextAlignmentRole:
            # Right-align numbers for better readability
            if isinstance(value, (int, float)):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        return None

    def update_rows(
        self,
        rows: list[dict[str, Any]],
        headers: list[str] | None = None,
        cols: list[str] | None = None,
    ) -> None:
        new_headers = list(headers) if headers is not None else self._headers
        new_cols = list(cols) if cols is not None else self._cols
        self._validate_column_schema(new_headers, new_cols)
        new_rows = deepcopy(rows)

        self.beginResetModel()
        self._rows = new_rows
        self._headers = new_headers
        self._cols = new_cols
        self.endResetModel()

    def sort(
        self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder
    ) -> None:
        if not 0 <= column < min(self.columnCount(), len(self._cols)):
            _logger.warning("SimpleTableModel: ignoring invalid sort column %s", column)
            return

        key_field = self._cols[column]

        try:
            sorted_rows = sorted(
                enumerate(self._rows),
                key=lambda entry: self._sort_value(entry[1].get(key_field)),
                reverse=order == Qt.SortOrder.DescendingOrder,
            )
        except Exception as error:  # noqa: BLE001 - sort must not corrupt model state
            _logger.warning(
                "SimpleTableModel: sort failed for column %s, key_field=%s: %s",
                column,
                key_field,
                error,
            )
            return

        row_mapping = {
            old_row: new_row for new_row, (old_row, _row) in enumerate(sorted_rows)
        }
        persistent_indexes = [
            index
            for index in self.persistentIndexList()
            if index.isValid() and index.row() in row_mapping
        ]
        self.layoutAboutToBeChanged.emit()
        self._rows = [row for _old_row, row in sorted_rows]
        updated_indexes = [
            self.index(row_mapping[index.row()], index.column())
            for index in persistent_indexes
        ]
        self.changePersistentIndexList(persistent_indexes, updated_indexes)
        self.layoutChanged.emit()

    @staticmethod
    def _sort_value(value: Any) -> tuple[int, int | float | str, str]:
        """Order nulls, numeric values, and text values without mixed-type errors."""
        if value is None:
            return 0, 0, ""
        if isinstance(value, (int, float)):
            return 1, value, ""
        text = str(value)
        return 2, text.casefold(), text

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = 0,
    ) -> object | None:
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation == Qt.Orientation.Horizontal
        ):
            return self._headers[section]
        return None
