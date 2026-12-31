from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class _TagCatalogWorkerSignals(QObject):
    completed = Signal(object)
