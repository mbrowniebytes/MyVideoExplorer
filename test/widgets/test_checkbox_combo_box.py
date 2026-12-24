from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QWidget

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.widgets.combo_boxes.checkbox_combo_box import CheckboxComboBox


def test_checkbox_combo_box_should_display_and_notify_selection(qtbot):
    checkbox_combo = CheckboxComboBox()
    qtbot.addWidget(checkbox_combo.widget)
    checkbox_combo.set_items(["Alpha", "Beta", "Gamma"])
    changes: list[list[str]] = []
    checkbox_combo.selection_changed.connect(changes.append)

    checkbox_combo.set_selected_items(["Beta"], emit_signal=True)
    assert checkbox_combo.selected_items() == ["Beta"]
    assert checkbox_combo.widget.currentText() == "Beta"
    assert changes == [["Beta"]]

    checkbox_combo.set_selected_items(["Beta"], emit_signal=True)
    assert changes == [["Beta"]]

    checkbox_combo.set_selected_items(["Alpha", "Gamma"], emit_signal=True)
    assert checkbox_combo.selected_items() == ["Alpha", "Gamma"]
    assert checkbox_combo.widget.currentText() == "2 selected"
    assert changes[-1] == ["Alpha", "Gamma"]

    checkbox_combo.clear_selection()
    assert checkbox_combo.widget.currentText() == "Any"
    checkbox_combo.select_all()
    assert checkbox_combo.widget.currentText() == "Any"


def test_checkbox_combo_box_should_handle_duplicate_and_comma_labels(qtbot):
    checkbox_combo = CheckboxComboBox()
    qtbot.addWidget(checkbox_combo.widget)
    items = ["Action, Comedy", "Drama", "Drama", "Thriller"]
    checkbox_combo.set_items(items)

    assert checkbox_combo.widget.count() == 3
    checkbox_combo.set_selected_items(["Action, Comedy"])
    assert checkbox_combo.selected_items() == ["Action, Comedy"]
    assert checkbox_combo.widget.currentText() == "Action, Comedy"

    changes: list[list[str]] = []
    checkbox_combo.selection_changed.connect(changes.append)
    checkbox_combo.set_items(
        items,
        selected_items=["Action, Comedy"],
        emit_signal=True,
    )
    assert checkbox_combo.selected_items() == ["Action, Comedy"]
    assert checkbox_combo.widget.currentText() == "Action, Comedy"
    assert changes == []

    checkbox_combo.set_items(
        items,
        selected_items=["Action, Comedy", "Drama"],
        emit_signal=True,
    )
    assert changes == [["Action, Comedy", "Drama"]]
    assert checkbox_combo.widget.currentText() == "2 selected"

    checkbox_combo.set_items(
        items,
        selected_items=["Drama"],
        emit_signal=True,
    )
    assert changes == [["Action, Comedy", "Drama"], ["Drama"]]
    assert checkbox_combo.widget.currentText() == "Drama"

    checkbox_combo.set_items(
        items,
        selected_items=[],
        emit_signal=True,
    )
    assert changes == [["Action, Comedy", "Drama"], ["Drama"], []]
    assert checkbox_combo.widget.currentText() == "Any"


def test_checkbox_combo_box_should_use_injected_summary_strings(qtbot):
    lang = LangEn()
    lang.ui.widgets.multi_select_any = "All items"
    lang.ui.widgets.multi_select_selected = "{count} chosen"
    checkbox_combo = CheckboxComboBox(lang=lang)
    qtbot.addWidget(checkbox_combo.widget)
    checkbox_combo.set_items(["Alpha", "Beta", "Gamma"])

    assert checkbox_combo.widget.currentText() == "All items"

    checkbox_combo.set_selected_items(["Alpha", "Beta"])

    assert checkbox_combo.widget.currentText() == "2 chosen"


def test_checkbox_combo_box_should_open_menu_at_public_anchor(qtbot, monkeypatch):
    checkbox_combo = CheckboxComboBox()
    anchor = QWidget()
    qtbot.addWidget(checkbox_combo.widget)
    qtbot.addWidget(anchor)
    anchor.setGeometry(10, 20, 100, 30)
    positions: list[QPoint] = []
    monkeypatch.setattr(
        checkbox_combo._menu, "exec", lambda position: positions.append(position)
    )

    checkbox_combo.show_popup(anchor)

    assert positions == [anchor.mapToGlobal(anchor.rect().bottomLeft())]
