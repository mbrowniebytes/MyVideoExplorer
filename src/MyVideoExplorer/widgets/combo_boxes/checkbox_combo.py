from __future__ import annotations

from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QWidget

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
