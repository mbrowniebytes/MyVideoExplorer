from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLineEdit, QWidget

from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.text.name_validation import validate_name
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class NameWidget(QLineEdit):
    """A QLineEdit that validates on blur and explicit form submission.

    Invalid input receives a shared error outline and a tooltip explaining
    which characters are allowed; valid edits clear the feedback.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ui_utils = UIUtils()
        self._apply_theme()
        self.textChanged.connect(self._clear_error_when_valid)
        self.editingFinished.connect(self._on_editing_finished)

    def _apply_theme(self) -> None:
        """Apply the current theme font to the line edit."""
        self.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size))

    def _on_editing_finished(self) -> None:
        """Validate the current text on blur and update visual feedback."""
        text = self.text().strip()
        is_valid, error_msg = validate_name(text)
        if is_valid:
            self.clear_validation_error()
        else:
            self.set_validation_error(error_msg)

    def set_validation_error(self, message: str | None = None) -> None:
        """Show validation feedback from an explicit form submission."""
        if message is None:
            _is_valid, message = validate_name(self.text().strip())
        self.setToolTip(message)
        self._set_error_border()

    def clear_validation_error(self) -> None:
        """Clear the validation feedback after the text is corrected."""
        self.setToolTip("")
        self._clear_error_border()

    def _clear_error_when_valid(self, text: str) -> None:
        is_valid, _error_msg = validate_name(text.strip())
        if is_valid:
            self.clear_validation_error()

    def _set_error_border(self) -> None:
        """Outline the text box with an error border."""
        self._ui_utils.set_error_border(self, True)

    def _clear_error_border(self) -> None:
        """Remove the error border styling."""
        self._ui_utils.set_error_border(self, False)

    def apply_theme(self) -> None:
        """Re-apply theme styling (called by parent on theme switch)."""
        self._apply_theme()
