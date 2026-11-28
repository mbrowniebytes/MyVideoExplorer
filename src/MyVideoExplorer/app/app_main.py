"""Application startup helper.

Contains the run() function that starts the QApplication, builds the App,
handles the loading splash, and performs top-level exception handling.
This module centralizes startup logic so main.py can remain a thin launcher.
"""

import datetime as dt
import logging
import sys
import traceback
from importlib import import_module
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow

from MyVideoExplorer.app.app import App
from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.app.app_environment import (
    IS_DEVELOPMENT,
    ensure_required_directories,
)
from MyVideoExplorer.app_loading.app_loading_controller import AppLoadingController
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.utils.file_util import FileUtil
from MyVideoExplorer.utils.log_util import LogUtil

_logger = logging.getLogger(__name__)
_APP_NAME = "MyVideoExplorer"


def _load_application_icon() -> QIcon | None:
    """Load the optional application icon without making startup depend on it."""
    icon_path = "asset/app.png"
    try:
        icon = QIcon(FileUtil.get_resource_path(icon_path))
        if icon.isNull():
            raise ValueError("unsupported or invalid image data")
        return icon
    except Exception as exc:
        _logger.warning(
            "Unable to load optional application icon %s: %s", icon_path, exc
        )
        return None


def _emergency_log(message: str, exc_info: bool = False) -> None:
    """Fallback file logger used if configured logging isn't available."""
    try:
        log_dir = Path("log")
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "app.log"
        with log_file.open("a", encoding="utf-8") as f:
            ts = dt.datetime.now(dt.UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"{ts} - EMERGENCY - {message}\n")
            if exc_info:
                f.write(traceback.format_exc())
                f.write("\n")
                f.flush()
    except Exception:
        # Nothing we can reasonably do if emergency logging fails
        pass


def _run_event_loop() -> int:
    """Start the Qt-integrated asyncio loop only after startup is complete."""
    qt_asyncio = import_module("PySide6.QtAsyncio")
    return qt_asyncio.run()


def run() -> int:
    """Run the application and return the process exit code."""
    container = None
    app_instance = None

    try:
        qapp = QApplication(sys.argv)
        qapp.setApplicationName(_APP_NAME)
        app_icon = _load_application_icon()
        if app_icon is not None:
            qapp.setWindowIcon(app_icon)
        ensure_required_directories()

        # Configure early logging and settings (used to decide whether to show splash)
        log_util = LogUtil.get_default().configure("error")
        show_loading = SettingsState.prepare_startup(log_util)

        loading_ctrl = None
        if show_loading:
            loading_ctrl = AppLoadingController()
            # Show top-level splash before creating the main window to avoid flicker
            loading_ctrl.show_top_level(None, qapp)

        # Create the main application window once
        window = QMainWindow()
        window.setWindowTitle(_APP_NAME)
        if app_icon is not None:
            window.setWindowIcon(app_icon)
        window.resize(800, 600)
        window.hide()

        if show_loading:
            # Suppress updates while building UI to avoid intermediate repaints
            window.setUpdatesEnabled(False)

        # Create container (sets up logging hooks, DI, etc.)
        container = AppContainer(window)
        sys.excepthook = container.log_util.handle_exception

        # Build and initialize the app UI off-screen
        app_instance = App(qapp, container, window)
        main_widget = app_instance.build()
        window.setCentralWidget(main_widget)
        app_instance.initialize()

        if show_loading and loading_ctrl is not None:
            window.setUpdatesEnabled(True)
            window.show()
            qapp.processEvents()
            loading_ctrl.remove(None, qapp)
        else:
            window.show()

        # Run the event loop integrated with asyncio
        exit_code = _run_event_loop()

        # Clean shutdown
        app_instance.close()
        return exit_code

    except Exception as exc:  # pragma: no cover - top-level guard
        if container is None:
            _emergency_log(f"Unhandled exception: {exc}", exc_info=True)
        else:
            try:
                container.log_util.error(
                    "Unhandled exception in main",
                    extra_info={
                        "exc_type": type(exc).__name__,
                        "exc_value": str(exc),
                    },
                )
                tb = "".join(
                    traceback.format_exception(type(exc), exc, exc.__traceback__)
                )
                container.log_util.error(tb)
            except Exception:
                _emergency_log(f"Logging during exception failed: {exc}", exc_info=True)

        if IS_DEVELOPMENT:
            raise

    return -1
