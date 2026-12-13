from __future__ import annotations

import logging
import random
from collections.abc import Callable
from pathlib import Path
from typing import cast

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.lang.lang_loader import LangLoader
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil

_logger = logging.getLogger(__name__)


class AppLoadingWidget(QWidget):
    """Splash screen widget shown during application startup with a fade-out animation."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._app_pixmap = self._load_app_pixmap()
        self._removal_started = False
        self._setup_ui()

    @staticmethod
    def _load_app_pixmap() -> QPixmap | None:
        """Load the optional splash artwork without making startup depend on it."""
        path_to_icon = "asset/app.png"
        try:
            path_to_icon = FileUtil.get_resource_path(path_to_icon)
            pixmap = QPixmap()
            if not pixmap.loadFromData(Path(path_to_icon).read_bytes()):
                raise ValueError("unsupported or invalid image data")
            return pixmap.scaled(
                512,
                512,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        except Exception as exc:  # noqa: BLE001 - optional asset must not break startup
            _logger.warning(
                "Unable to load optional splash image %s: %s", path_to_icon, exc
            )
            return None

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        app_label = QLabel("MyVideoExplorer", parent=self)
        app_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        app_label.setStyleSheet(APP_THEME.loading_label_qss())
        layout.addWidget(app_label)

        if self._app_pixmap is not None:
            icon_label = QLabel(parent=self)
            icon_label.setPixmap(self._app_pixmap)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(icon_label)

        lang = LangLoader.get_lang("en")
        if lang.loading_messages:
            msg = random.choice(lang.loading_messages)
        else:
            msg = "Loading..."
            _logger.warning(
                "Unable to show splash messages: no loading messages configured"
            )
        loading_label = QLabel(msg, parent=self)
        loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        loading_label.setStyleSheet(APP_THEME.loading_label_qss())
        layout.addWidget(loading_label)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            try:
                widget = cast(QWidget, watched)
                self.setGeometry(widget.rect())
            except RuntimeError as exc:
                _logger.warning(
                    "Unable to resize splash overlay: %s", exc, exc_info=True
                )
        return super().eventFilter(watched, event)

    def show_splash(self, main_window: QMainWindow | None, app: QApplication) -> None:
        """Show this loading widget as a top-level splash window centered over the main window.

        If main_window is None, center on the primary screen. This avoids creating or
        showing the main QMainWindow before it's ready and prevents a small native window
        from briefly appearing.
        """
        self._removal_started = False
        try:
            self.setParent(None)
            self.setWindowFlag(Qt.WindowType.Window, True)
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        except RuntimeError as exc:
            _logger.warning(
                "Unable to configure top-level splash: %s", exc, exc_info=True
            )
            self._cleanup_overlay(None)
            return

        try:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        except RuntimeError as exc:
            _logger.warning(
                "Unable to configure splash translucent background: %s",
                exc,
                exc_info=True,
            )

        positioned = False
        if main_window is not None:
            try:
                main_geo = main_window.frameGeometry()
                self.resize(main_geo.width(), main_geo.height())
                self.move(main_geo.left(), main_geo.top())
                positioned = True
            except RuntimeError as exc:
                _logger.warning(
                    "Unable to position splash over the main window: %s",
                    exc,
                    exc_info=True,
                )

        if not positioned:
            try:
                screen = app.primaryScreen()
            except RuntimeError as exc:
                screen = None
                _logger.warning(
                    "Unable to inspect the primary screen for splash placement: %s",
                    exc,
                    exc_info=True,
                )
            if screen:
                try:
                    geo = screen.availableGeometry()
                    w = min(800, geo.width())
                    h = min(600, geo.height())
                    x = geo.left() + (geo.width() - w) // 2
                    y = geo.top() + (geo.height() - h) // 2
                    self.setGeometry(x, y, w, h)
                except RuntimeError as exc:
                    _logger.warning(
                        "Unable to center splash on the primary screen: %s",
                        exc,
                        exc_info=True,
                    )
            else:
                _logger.warning(
                    "Unable to position splash: no primary screen available"
                )

        try:
            self.show()
            app.processEvents()
        except RuntimeError as exc:
            _logger.warning("Unable to show splash window: %s", exc, exc_info=True)
            self._cleanup_overlay(None)

    def create_overlay_with_main(
        self, window: QMainWindow, main_widget: QWidget, app: QApplication
    ) -> QWidget:
        """Create an overlay container containing the main widget with this loading widget on top.

        Returns the container widget which owns both child widgets.
        """
        self._removal_started = False
        main_parent = main_widget.parentWidget()
        container_widget: QWidget | None = None

        try:
            container_widget = QWidget(window)
            container_layout = QVBoxLayout(container_widget)
            container_layout.setContentsMargins(0, 0, 0, 0)
            container_layout.addWidget(main_widget)

            # Reparent the loading widget into the container so it overlays the main UI
            # Also clear any window flags that would keep the splash as a top-level on-top window
            try:
                self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
                self.setWindowFlag(Qt.WindowType.Window, False)
                self.setWindowFlag(Qt.WindowType.FramelessWindowHint, False)
            except RuntimeError as exc:
                _logger.warning(
                    "Unable to configure splash overlay flags: %s",
                    exc,
                    exc_info=True,
                )

            self.setParent(container_widget)
            self.raise_()
            self.show()

            try:
                self.setGeometry(container_widget.rect())
            except RuntimeError as exc:
                _logger.warning("Unable to size splash overlay: %s", exc, exc_info=True)

            container_widget.installEventFilter(self)
            try:
                app.processEvents()
            except RuntimeError as exc:
                _logger.warning(
                    "Unable to process events while creating splash overlay: %s",
                    exc,
                    exc_info=True,
                )
            window.setCentralWidget(container_widget)
            return container_widget
        except RuntimeError as exc:
            _logger.warning("Unable to create splash overlay: %s", exc, exc_info=True)
            if container_widget is not None:
                main_widget_restored = self._attempt_lifecycle_action(
                    "restore main widget parent",
                    lambda: self._restore_parent(
                        main_widget, container_widget, main_parent
                    ),
                )
                self._cleanup_overlay(None)
                if main_widget_restored is True:
                    self._attempt_lifecycle_action(
                        "delete incomplete overlay container",
                        container_widget.deleteLater,
                    )
                else:
                    _logger.error(
                        "Retaining incomplete splash container to protect the main widget"
                    )
            raise

    @staticmethod
    def _restore_parent(
        widget: QWidget, current_parent: QWidget, previous_parent: QWidget | None
    ) -> bool:
        if widget.parentWidget() is current_parent:
            widget.setParent(previous_parent)
        return widget.parentWidget() is not current_parent

    def fade_and_remove(
        self, container_widget: QWidget | None, app: QApplication, duration: int = 750
    ) -> None:
        """Fade out this loading overlay and remove it, revealing the main UI."""
        if self._removal_started:
            return
        self._removal_started = True

        try:
            effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effect)
            effect.setOpacity(1.0)

            anim = QPropertyAnimation(effect, b"opacity")
            anim.setStartValue(1.0)
            anim.setEndValue(0.0)
            anim.setDuration(duration)
            anim.setEasingCurve(QEasingCurve.Type.InOutQuad)

            # Keep a reference on the splash to avoid GC while running
            self._startup_anim = anim

            def _on_fade_finished():
                self._cleanup_overlay(container_widget)

            def _start_fade():
                try:
                    anim.start()
                except RuntimeError as exc:
                    _logger.warning(
                        "Unable to start splash fade: %s", exc, exc_info=True
                    )
                    self._cleanup_overlay(container_widget)

            anim.finished.connect(_on_fade_finished)
            QTimer.singleShot(50, self, _start_fade)
        except RuntimeError as exc:
            _logger.warning("Unable to configure splash fade: %s", exc, exc_info=True)
            self._cleanup_overlay(container_widget)

    def _cleanup_overlay(self, container_widget: QWidget | None) -> None:
        """Clean up the loading overlay after the fade animation completes."""
        self._removal_started = True
        if container_widget is not None:
            self._attempt_lifecycle_action("hide splash overlay", self.hide)
            self._attempt_lifecycle_action(
                "detach splash overlay", lambda: self.setParent(None)
            )
            self._attempt_lifecycle_action("delete splash overlay", self.deleteLater)
            self._attempt_lifecycle_action(
                "clear splash opacity effect",
                lambda: self.setGraphicsEffect(cast(QGraphicsEffect, None)),
            )
            self._attempt_lifecycle_action(
                "refresh overlay container", container_widget.update
            )
        else:
            self._attempt_lifecycle_action("hide splash", self.hide)
            self._attempt_lifecycle_action("close splash", self.close)
            self._attempt_lifecycle_action("delete splash", self.deleteLater)

    @staticmethod
    def _attempt_lifecycle_action(
        operation: str, action: Callable[[], object]
    ) -> object | None:
        try:
            return action()
        except RuntimeError as exc:
            _logger.warning("Unable to %s: %s", operation, exc, exc_info=True)
            return None
