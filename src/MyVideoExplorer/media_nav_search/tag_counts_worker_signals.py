from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class _TagCountsWorkerSignals(QObject):
    completed = Signal(object)
