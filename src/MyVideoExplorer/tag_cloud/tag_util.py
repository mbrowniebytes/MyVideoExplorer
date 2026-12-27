from __future__ import annotations

import re

from PySide6.QtWidgets import QToolButton

from MyVideoExplorer.utils.ui.contrast_util import get_contrast_text_color  # noqa: F401

# Shared name validation pattern for tags, filters, and media folder names.
# Allows ASCII letters/digits, spaces, and selected ASCII punctuation; excludes
# slashes, backslashes, quotes, and control characters for JSON safety.
VALID_NAME_PATTERN = re.compile(r"^[A-Za-z0-9 _|!@#$%^&{}\[\](),.:+~*=\-]+$")


def validate_name(name: str) -> tuple[bool, str]:
    """Validate a name for tags, filters, or media folder labels.

    Args:
        name: The name to validate.

    Returns:
        A tuple of (is_valid, error_message). If valid, error_message is empty.
    """
    cleaned = name.strip()
    if not cleaned:
        return False, "Name cannot be empty."
    if not VALID_NAME_PATTERN.fullmatch(cleaned):
        return (
            False,
            (
                "Name may only contain ASCII letters, numbers, spaces,\nand the symbols: "
                "- _ | ! @ # $ % ^ & { } [ ] ( ) , . : + ~ * ="
            ),
        )
    return True, ""


def style_painter_button(button: QToolButton, color: str) -> None:
    """Style a palette tool button with background color and standard border."""
    from MyVideoExplorer.theme.theme import APP_THEME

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
