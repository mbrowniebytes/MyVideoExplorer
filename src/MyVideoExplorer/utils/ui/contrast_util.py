from __future__ import annotations

from PySide6.QtGui import QColor


def get_contrast_text_color(color: str) -> str:
    """Return #000000 or #ffffff depending on background luminance for high contrast."""
    background = QColor(color)
    if not background.isValid():
        return "#000000"
    luminance = (
        0.299 * background.red()
        + 0.587 * background.green()
        + 0.114 * background.blue()
    )
    return "#000000" if luminance > 150 else "#ffffff"
