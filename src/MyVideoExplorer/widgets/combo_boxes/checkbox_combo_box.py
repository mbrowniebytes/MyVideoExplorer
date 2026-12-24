from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QComboBox, QMenu, QWidget

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.theme import APP_THEME


class _CheckboxCombo(QComboBox):
    """Internal QComboBox subclass that overrides showPopup to display a custom menu."""

    custom_popup = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        APP_THEME.setup_combo_box(self)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        line_edit = self.lineEdit()
        if line_edit is not None:
            line_edit.setReadOnly(True)

    def showPopup(self, *args: Any, **kwargs: Any) -> None:
        """Emit the custom_popup signal instead of showing the default dropdown."""
        self.custom_popup.emit()


class CheckboxComboBox(QObject):
    """Combo box widget that allows selecting multiple items via checkboxes.

    Emits ``selection_changed`` whenever the set of checked items changes.
    """

    selection_changed = Signal(list)

    def __init__(
        self, parent: QWidget | None = None, lang: LangEn | None = None
    ) -> None:
        super().__init__(parent)
        self._strings = (lang or LangEn()).ui.widgets
        self._combo: _CheckboxCombo = _CheckboxCombo(parent)
        self._combo.custom_popup.connect(self._show_menu)

        self._menu: QMenu = QMenu(self._combo)
        self._actions: dict[str, QAction] = {}
        self._menu.triggered.connect(self._on_triggered)

    @property
    def widget(self) -> QComboBox:
        """Return the underlying QComboBox widget for layout purposes."""
        return self._combo

    def set_items(
        self,
        items: Sequence[str],
        *,
        selected_items: Sequence[str] | None = None,
        emit_signal: bool = False,
    ) -> None:
        """Set the list of checkable items.

        Args:
            items: List of item labels.
            selected_items: Optional subset to select after rebuilding.
                When omitted, retain selections whose labels still exist.
            emit_signal: Whether a changed selection should be announced.
        """
        previous_selection = self.selected_items()
        unique_items = list(dict.fromkeys(items))
        self._menu.clear()
        self._actions.clear()
        self._combo.clear()
        for item in unique_items:
            action = QAction(item, self._menu)
            action.setCheckable(True)
            action.setChecked(False)
            self._actions[item] = action
            self._menu.addAction(action)
            self._combo.addItem(item)
        requested_selection = (
            previous_selection if selected_items is None else selected_items
        )
        selected = set(requested_selection)
        new_selection = [item for item in self._actions if item in selected]
        for item, action in self._actions.items():
            action.setChecked(item in selected)
        self._update_display()
        if emit_signal and set(new_selection) != set(previous_selection):
            self.selection_changed.emit(new_selection)

    def set_selected_items(
        self, items: Sequence[str], *, emit_signal: bool = False
    ) -> None:
        """Set a subset of items without exposing menu actions to callers.

        Programmatic updates are silent by default; callers can opt into a
        single notification when applying an external selection.
        """
        selected = set(items)
        new_selection = [item for item in self._actions if item in selected]
        previous_selection = self.selected_items()
        if new_selection == previous_selection:
            self._update_display()
            return

        for item, action in self._actions.items():
            action.setChecked(item in selected)
        self._update_display()
        if emit_signal:
            self.selection_changed.emit(new_selection)

    def selected_items(self) -> list[str]:
        """Return the list of currently selected (checked) items."""
        return [item for item, action in self._actions.items() if action.isChecked()]

    def select_all(self) -> None:
        """Check all items."""
        self.set_selected_items(list(self._actions), emit_signal=True)

    def clear_selection(self) -> None:
        """Uncheck all items."""
        self.set_selected_items([], emit_signal=True)

    def show_popup(self, anchor: QWidget | None = None) -> None:
        """Show the selection menu below an optional external anchor widget."""
        target = anchor if anchor is not None else self._combo
        self._menu.exec(target.mapToGlobal(target.rect().bottomLeft()))

    def _show_menu(self) -> None:
        """Show the checkbox menu when the combo box is activated."""
        self.show_popup()

    def _on_triggered(self, action: QAction) -> None:
        """Handle menu item trigger (toggle check state).

        Args:
            action: The triggered QAction.
        """
        self._update_display()
        self.selection_changed.emit(self.selected_items())

    def _update_display(self) -> None:
        """Update the combo box display text based on selected items."""
        selected = self.selected_items()
        if not selected or len(selected) == len(self._actions):
            summary = self._strings.multi_select_any
        elif len(selected) == 1:
            summary = selected[0]
        else:
            summary = self._strings.multi_select_selected.format(
                count=len(selected)
            )
        self._combo.setCurrentIndex(-1)
        self._combo.setEditText(summary)
