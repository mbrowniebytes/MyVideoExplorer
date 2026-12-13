from __future__ import annotations

import logging

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
)

from MyVideoExplorer.app.app_builder import AppBuilder
from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.app.app_state_handler import AppStateHandler

_logger = logging.getLogger(__name__)


class App:
    def __init__(
        self,
        app: QApplication,
        container: AppContainer,
        window: QMainWindow,
    ) -> None:
        self.app = app
        self.window = window
        self.container = container
        self.builder = AppBuilder(container, app, window)
        self.state_handler = AppStateHandler(container, window)
        self._closed = False

    def build(self) -> QWidget:
        return self.builder.build()

    def initialize(self) -> None:
        self.state_handler.initialize()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        errors: list[Exception] = []
        for close_action in (self.container.close, self.state_handler.close):
            try:
                close_action()
            except Exception as error:  # noqa: BLE001 - quit-path error collection
                errors.append(error)
        if errors:
            for err in errors:
                try:
                    _logger.error("Close step failed: %s: %s", type(err).__name__, err)
                except Exception:  # noqa: BLE001 - quit-path logging must not raise
                    pass
            raise ExceptionGroup("Failed to close application resources", errors)
