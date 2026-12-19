from __future__ import annotations

from unittest.mock import patch

from PySide6.QtCore import Qt

from MyVideoExplorer.folder_list.folder_list_header import FolderListHeader
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.theme import APP_THEME


def test_sort_combo_should_expose_requested_sort_options(qtbot):
    header = FolderListHeader(LangEn())
    qtbot.addWidget(header)

    combo = header.sort_combo
    sort_values = [
        "default",
        "last_played",
        "qty_played",
        "filter_sort",
    ]
    assert [combo.itemData(index) for index in range(combo.count())] == sort_values
    assert [combo.itemText(index) for index in range(combo.count())] == [
        "Default (A-Z)",
        "Last Played",
        "Qty Played",
        "Filter Sort (Default)",
    ]
    assert combo.itemText(0) == "Default (A-Z)"
    filter_sort_index = combo.findData("filter_sort", Qt.ItemDataRole.UserRole)
    assert combo.itemText(filter_sort_index) == "Filter Sort (Default)"

    header.set_filter_sort_label("Last Played")
    assert combo.itemText(filter_sort_index) == "Filter Sort (Last Played)"

    sort_changes = []
    header.sort_changed.connect(sort_changes.append)
    for sort_value in [*sort_values[1:], sort_values[0]]:
        combo.setCurrentIndex(combo.findData(sort_value, Qt.ItemDataRole.UserRole))
    assert sort_changes == [*sort_values[1:], sort_values[0]]


def test_select_filter_sort_mode_should_emit_one_sort_change(qtbot):
    header = FolderListHeader(LangEn())
    qtbot.addWidget(header)
    sort_changes = []
    header.sort_changed.connect(sort_changes.append)

    header.select_filter_sort_mode()

    assert header.sort_combo.currentData(Qt.ItemDataRole.UserRole) == "filter_sort"
    assert sort_changes == ["filter_sort"]

    header.select_filter_sort_mode()
    assert sort_changes == ["filter_sort"]


def test_sort_order_combo_should_expose_direction_options_and_emit_changes(qtbot):
    with patch.object(APP_THEME, "get_icon", wraps=APP_THEME.get_icon) as get_icon:
        header = FolderListHeader(LangEn())
    qtbot.addWidget(header)

    combo = header.sort_order_combo
    assert [combo.itemData(index) for index in range(combo.count())] == ["asc", "desc"]
    assert [combo.itemText(index) for index in range(combo.count())] == [" ", " "]
    assert [combo.itemIcon(index).isNull() for index in range(combo.count())] == [
        False,
        False,
    ]
    assert [
        combo.itemData(index, Qt.ItemDataRole.ToolTipRole) for index in range(2)
    ] == [
        "Ascending",
        "Descending",
    ]
    assert [
        combo.itemData(index, Qt.ItemDataRole.AccessibleTextRole) for index in range(2)
    ] == ["Ascending", "Descending"]
    assert [call.args[0] for call in get_icon.call_args_list[:2]] == [
        "fa6s.arrow-up-short-wide",
        "fa6s.arrow-down-wide-short",
    ]
    assert combo.currentData(Qt.ItemDataRole.UserRole) == "asc"

    sort_orders = []
    header.sort_order_changed.connect(sort_orders.append)
    combo.setCurrentIndex(combo.findData("desc", Qt.ItemDataRole.UserRole))
    combo.setCurrentIndex(combo.findData("asc", Qt.ItemDataRole.UserRole))
    assert sort_orders == ["desc", "asc"]
