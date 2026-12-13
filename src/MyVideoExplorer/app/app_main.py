"""Application startup helper.

Contains the run() function that starts the QApplication, builds the App,
handles the loading splash, and performs top-level exception handling.
This module centralizes startup logic so main.py can remain a thin launcher.
"""

from __future__ import annotations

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
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.logging.log_util import LogUtil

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
    except Exception as exc:  # noqa: BLE001 - optional asset must not break startup
        _logger.warning(
            "Unable to load optional application icon %s: %s", icon_path, exc
        )
        return None


def _emergency_log(
    message: str,
    exc_info: bool = False,
    error: Exception | None = None,
) -> None:
    """Fallback file logger used if configured logging isn't available."""
    ts = dt.datetime.now(dt.UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    fallback_message = f"{ts} - EMERGENCY - {message}\n"
    fallback_traceback = ""
    try:
        if error is not None:
            fallback_traceback = "".join(traceback.format_exception(error))
        elif exc_info:
            fallback_traceback = traceback.format_exc()
    except Exception:  # noqa: BLE001 - emergency logging must never raise
        pass

    try:
        log_dir = Path("log")
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "app.log"
        with log_file.open("a", encoding="utf-8") as f:
            f.write(fallback_message)
            if fallback_traceback:
                f.write(fallback_traceback)
                f.write("\n")
    except Exception:  # noqa: BLE001 - emergency logging must never raise
        # Nothing we can reasonably do if emergency logging fails
        pass

    if IS_DEVELOPMENT:
        try:
            sys.stdout.write(fallback_message)
            if fallback_traceback:
                sys.stdout.write(fallback_traceback)
                sys.stdout.write("\n")
            sys.stdout.flush()
        except Exception:  # noqa: BLE001 - emergency logging must never raise
            pass


def _summarize_cleanup_errors(errors: list[Exception]) -> str:
    """Flatten (possibly nested) ExceptionGroups into one compact digest line."""
    flat: list[str] = []

    def walk(err: BaseException, prefix: str) -> None:
        if isinstance(err, BaseExceptionGroup):
            for sub in err.exceptions:
                walk(sub, f"{prefix}{err.message}: ")
        else:
            flat.append(f"{prefix}{type(err).__name__}: {err}")

    for err in errors:
        walk(err, "")
    return "; ".join(flat)


def _report_startup_error(error: Exception, container: AppContainer | None) -> None:
    """Report startup or cleanup errors without replacing their traceback."""
    formatted_traceback = "".join(
        traceback.format_exception(type(error), error, error.__traceback__)
    )
    if container is None:
        _emergency_log(f"Unhandled exception: {error}", error=error)
        return

    try:
        container.log_util.error(
            "Unhandled exception in main",
            extra_info={
                "exc_type": type(error).__name__,
                "exc_value": str(error),
            },
        )
        container.log_util.error(formatted_traceback)
    except Exception as logging_error:  # noqa: BLE001 - fall back to emergency log
        _emergency_log(
            f"Logging during exception failed: {logging_error}",
            error=error,
        )


def _run_event_loop() -> int:
    """Start the Qt-integrated asyncio loop only after startup is complete."""
    qt_asyncio = import_module("PySide6.QtAsyncio")
    return qt_asyncio.run()


def run() -> int:
    """Run the application and return the process exit code."""
    container: AppContainer | None = None
    app_instance: App | None = None
    loading_ctrl: AppLoadingController | None = None
    qapp: QApplication | None = None
    window: QMainWindow | None = None
    startup_log_util: LogUtil | None = None
    startup_error: Exception | None = None
    cleanup_errors: list[Exception] = []
    exit_code = -1
    previous_excepthook = sys.excepthook
    updates_disabled = False
    splash_removal_started = False
    try:
        qapp = QApplication(sys.argv)
        qapp.setApplicationName(_APP_NAME)
        app_icon = _load_application_icon()
        if app_icon is not None:
            qapp.setWindowIcon(app_icon)
        ensure_required_directories()

        # Configure early logging and settings (used to decide whether to show splash)
        log_util = LogUtil.get_default().configure("error")
        startup_log_util = log_util
        show_loading = SettingsState.prepare_startup(log_util)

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
            updates_disabled = True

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
            updates_disabled = False
            window.show()
            qapp.processEvents()
            loading_ctrl.remove(None, qapp)
            splash_removal_started = True
        else:
            window.show()

        # Run the event loop integrated with asyncio
        exit_code = _run_event_loop()
    except Exception as error:  # noqa: BLE001 - top-level startup guard
        startup_error = error
        _report_startup_error(error, container)

    if container is not None:
        if app_instance is not None:
            try:
                app_instance.close()
            except Exception as error:  # noqa: BLE001 - quit-path error collection
                cleanup_errors.append(error)
        else:
            for close_action in (
                container.close,
                container.log_util.close,
            ):
                try:
                    close_action()
                except Exception as error:  # noqa: BLE001 - quit-path error collection
                    cleanup_errors.append(error)
    elif startup_log_util is not None:
        try:
            startup_log_util.close()
        except Exception as error:  # noqa: BLE001 - quit-path error collection
            cleanup_errors.append(error)

    if loading_ctrl is not None and qapp is not None and not splash_removal_started:
        try:
            loading_ctrl.remove(None, qapp, duration=0)
            qapp.processEvents()
        except Exception as error:  # noqa: BLE001 - quit-path error collection
            cleanup_errors.append(error)

    if updates_disabled and window is not None:
        try:
            window.setUpdatesEnabled(True)
        except Exception as error:  # noqa: BLE001 - quit-path error collection
            cleanup_errors.append(error)

    if container is not None:
        current_excepthook = getattr(
            getattr(container, "log_util", None), "handle_exception", None
        )
        if sys.excepthook == current_excepthook:
            sys.excepthook = previous_excepthook

    if startup_error is not None:
        for error in cleanup_errors:
            startup_error.add_note(f"Cleanup also failed: {error}")
            _emergency_log(
                f"Cleanup after startup failure also failed: {error}",
                error=error,
            )
        if IS_DEVELOPMENT:
            raise startup_error.with_traceback(startup_error.__traceback__)
        return -1

    if cleanup_errors:
        cleanup_error: Exception = (
            cleanup_errors[0]
            if len(cleanup_errors) == 1
            else ExceptionGroup("Application cleanup failed", cleanup_errors)
        )
        summary = _summarize_cleanup_errors(cleanup_errors)
        _emergency_log(f"Application cleanup failed: {summary}", error=cleanup_error)
        _report_startup_error(cleanup_error, container)
        if IS_DEVELOPMENT:
            raise cleanup_error.with_traceback(cleanup_error.__traceback__)
        return -1

    return exit_code
