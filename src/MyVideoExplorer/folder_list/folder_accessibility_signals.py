from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class FolderAccessibilitySignals(QObject):
    completed = Signal(int, object)
