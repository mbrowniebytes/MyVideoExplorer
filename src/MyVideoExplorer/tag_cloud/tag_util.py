from __future__ import annotations

from PySide6.QtWidgets import QToolButton

from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.text.name_validation import validate_name
from MyVideoExplorer.utils.ui.contrast_util import get_contrast_text_color  # noqa: F401


def style_painter_button(button: QToolButton, color: str) -> None:
    """Style a palette tool button with background color and standard border."""
    button.setProperty("preserve_custom_style", True)
    button.setStyleSheet(
        APP_THEME.colored_button_qss(
            color, radius=3, padding="2px", border=True, bold=False
        )
    )


def validate_tag_name(
    name: str,
    *,
    empty_error: str | None = None,
    invalid_error: str | None = None,
) -> tuple[bool, str]:
    """Validate a tag name using the shared name validation pattern."""
    is_valid, error = validate_name(name)
    if is_valid:
        return is_valid, error
    if not name.strip() and empty_error is not None:
        return False, empty_error
    if invalid_error is not None:
        return False, invalid_error
    return False, error
