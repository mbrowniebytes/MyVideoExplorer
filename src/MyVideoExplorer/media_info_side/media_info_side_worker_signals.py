from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class _MediaInfoSideWorkerSignals(QObject):
    completed = Signal(object)
