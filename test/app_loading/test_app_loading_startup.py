from __future__ import annotations

import io
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

from MyVideoExplorer.app import app_main
from MyVideoExplorer.app_loading.app_loading_controller import AppLoadingController
from MyVideoExplorer.utils.filesystem.file_util import FileUtil


def test_emergency_log_in_development_should_write_console_and_file(
    tmp_path, monkeypatch
):
    console_output = io.StringIO()
    monkeypatch.setattr(app_main, "IS_DEVELOPMENT", True)
    monkeypatch.setattr(app_main.sys, "stdout", console_output)
    monkeypatch.chdir(tmp_path)

    try:
        raise RuntimeError("startup failed")
    except RuntimeError as error:
        app_main._emergency_log("Unable to start", error=error)

    console_text = console_output.getvalue()
    file_text = (tmp_path / "log" / "app.log").read_text(encoding="utf-8")
    for output in (console_text, file_text):
        assert "EMERGENCY - Unable to start" in output
        assert "Traceback (most recent call last):" in output
        assert "RuntimeError: startup failed" in output


def test_emergency_log_in_production_should_write_file_only(tmp_path, monkeypatch):
    console_output = io.StringIO()
    monkeypatch.setattr(app_main, "IS_DEVELOPMENT", False)
    monkeypatch.setattr(app_main.sys, "stdout", console_output)
    monkeypatch.chdir(tmp_path)

    try:
        raise RuntimeError("startup failed")
    except RuntimeError as error:
        app_main._emergency_log("Unable to start", error=error)

    assert console_output.getvalue() == ""
    file_text = (tmp_path / "log" / "app.log").read_text(encoding="utf-8")
    assert "EMERGENCY - Unable to start" in file_text
    assert "Traceback (most recent call last):" in file_text
    assert "RuntimeError: startup failed" in file_text


@pytest.mark.parametrize(
    ("show_loading", "icon_path", "icon_expected"),
    [
        (True, None, False),
        (True, Path(__file__).resolve().parents[2] / "asset/app.png", True),
        (False, Path(__file__).resolve().parents[2] / "asset/app.png", True),
    ],
)
def test_main_window_startup_should_set_identity_independent_of_splash(
    qtbot, tmp_path, monkeypatch, caplog, show_loading, icon_path, icon_expected
):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    qapp.setWindowIcon(QIcon())
    window = QMainWindow()
    qtbot.addWidget(window)
    startup_events = []
    log_util = MagicMock()
    log_util.configure.return_value = log_util
    container = SimpleNamespace(log_util=log_util)
    app_instance = MagicMock()
    app_instance.build.return_value = QWidget()

    monkeypatch.setattr(app_main, "QApplication", lambda _args: qapp)
    monkeypatch.setattr(app_main, "ensure_required_directories", lambda: None)
    monkeypatch.setattr(
        app_main, "LogUtil", SimpleNamespace(get_default=lambda: log_util)
    )
    monkeypatch.setattr(
        app_main,
        "SettingsState",
        SimpleNamespace(
            prepare_startup=lambda _log_util: (
                startup_events.append("prepare startup settings"),
                show_loading,
            )[1]
        ),
    )
    monkeypatch.setattr(app_main, "QMainWindow", lambda: window)

    def create_container(_window):
        startup_events.append("create app container")
        return container

    monkeypatch.setattr(app_main, "AppContainer", create_container)
    monkeypatch.setattr(app_main, "App", lambda *_args: app_instance)
    monkeypatch.setattr(app_main, "_run_event_loop", lambda: 0)
    monkeypatch.setattr(
        AppLoadingController,
        "show_top_level",
        lambda self, *_args: startup_events.append("show splash"),
    )
    monkeypatch.setattr(
        AppLoadingController, "remove", lambda self, *_args: self._widget.close()
    )
    monkeypatch.setattr(
        FileUtil,
        "get_resource_path",
        staticmethod(lambda _path: str(icon_path or tmp_path / "missing.png")),
    )
    monkeypatch.setattr(app_main.sys, "excepthook", app_main.sys.excepthook)

    with caplog.at_level(logging.WARNING):
        exit_code = app_main.run()

    assert exit_code == 0
    assert window.isVisible()
    assert window.centralWidget() is not None
    assert qapp.applicationName() == "MyVideoExplorer"
    assert window.windowTitle() == "MyVideoExplorer"
    app_instance.initialize.assert_called_once_with()
    app_instance.close.assert_called_once_with()
    assert startup_events[0] == "prepare startup settings"
    if show_loading:
        assert startup_events[1:] == ["show splash", "create app container"]
    else:
        assert startup_events[1:] == ["create app container"]
    if icon_expected:
        assert not qapp.windowIcon().isNull()
        assert not window.windowIcon().isNull()
    else:
        assert qapp.windowIcon().isNull()
        assert "optional application icon" in caplog.text
    if show_loading and not icon_expected:
        assert "optional splash image" in caplog.text


def _configure_startup_failure(
    monkeypatch, qtbot, stage: str, startup_error: RuntimeError
):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    window = QMainWindow()
    qtbot.addWidget(window)
    log_util = MagicMock()
    log_util.configure.return_value = log_util
    container = SimpleNamespace(log_util=log_util, close=MagicMock())
    app_instance = MagicMock()
    app_instance.build.return_value = QWidget()
    emergency_log = MagicMock()

    monkeypatch.setattr(app_main, "QApplication", lambda _args: qapp)
    monkeypatch.setattr(app_main, "ensure_required_directories", lambda: None)
    monkeypatch.setattr(
        app_main, "LogUtil", SimpleNamespace(get_default=lambda: log_util)
    )
    monkeypatch.setattr(
        app_main,
        "SettingsState",
        SimpleNamespace(prepare_startup=lambda _log_util: False),
    )
    monkeypatch.setattr(app_main, "_load_application_icon", lambda: None)
    monkeypatch.setattr(app_main, "QMainWindow", lambda: window)
    monkeypatch.setattr(app_main, "AppContainer", lambda _window: container)
    if stage == "app_construction":
        monkeypatch.setattr(app_main, "App", lambda *_args: _raise(startup_error))
    else:
        monkeypatch.setattr(app_main, "App", lambda *_args: app_instance)
    monkeypatch.setattr(app_main, "IS_DEVELOPMENT", True)
    monkeypatch.setattr(app_main, "_emergency_log", emergency_log)

    if stage == "build":
        app_instance.build.side_effect = startup_error
    elif stage == "initialize":
        app_instance.initialize.side_effect = startup_error
    else:
        monkeypatch.setattr(app_main, "_run_event_loop", lambda: _raise(startup_error))
    return app_instance, container, emergency_log


def _raise(error: Exception):
    raise error


@pytest.mark.parametrize(
    "stage", ["app_construction", "build", "initialize", "event_loop"]
)
def test_startup_failure_should_close_app_and_preserve_original_error(
    qtbot, monkeypatch, stage
):
    startup_error = RuntimeError(f"{stage} failed")
    app_instance, container, _emergency_log = _configure_startup_failure(
        monkeypatch, qtbot, stage, startup_error
    )
    original_excepthook = app_main.sys.excepthook

    with pytest.raises(RuntimeError) as raised:
        app_main.run()

    assert raised.value is startup_error
    if stage == "app_construction":
        container.close.assert_called_once_with()
        container.log_util.close.assert_called_once_with()
    else:
        app_instance.close.assert_called_once_with()
    assert app_main.sys.excepthook is original_excepthook


def test_cleanup_failure_should_not_replace_startup_error(qtbot, monkeypatch):
    startup_error = RuntimeError("event loop failed")
    app_instance, _container, emergency_log = _configure_startup_failure(
        monkeypatch, qtbot, "event_loop", startup_error
    )
    app_instance.close.side_effect = RuntimeError("cleanup failed")

    with pytest.raises(RuntimeError) as raised:
        app_main.run()

    assert raised.value is startup_error
    assert any("Cleanup also failed" in note for note in startup_error.__notes__)
    emergency_log.assert_called_once()


def test_logging_failure_should_fall_back_without_replacing_startup_error(
    qtbot, monkeypatch
):
    startup_error = RuntimeError("event loop failed")
    app_instance, container, emergency_log = _configure_startup_failure(
        monkeypatch, qtbot, "event_loop", startup_error
    )
    container.log_util.error.side_effect = RuntimeError("configured logger failed")

    with pytest.raises(RuntimeError) as raised:
        app_main.run()

    assert raised.value is startup_error
    app_instance.close.assert_called_once_with()
    emergency_log.assert_called_once()


def test_container_construction_failure_should_preserve_original_error(
    qtbot, monkeypatch
):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    error = RuntimeError("container construction failed")
    qtbot.addWidget(QMainWindow())
    log_util = MagicMock()
    log_util.configure.return_value = log_util
    emergency_log = MagicMock()
    monkeypatch.setattr(app_main, "QApplication", lambda _args: qapp)
    monkeypatch.setattr(app_main, "ensure_required_directories", lambda: None)
    monkeypatch.setattr(
        app_main, "LogUtil", SimpleNamespace(get_default=lambda: log_util)
    )
    monkeypatch.setattr(
        app_main,
        "SettingsState",
        SimpleNamespace(prepare_startup=lambda _log_util: False),
    )
    monkeypatch.setattr(app_main, "_load_application_icon", lambda: None)
    monkeypatch.setattr(app_main, "QMainWindow", QMainWindow)
    monkeypatch.setattr(app_main, "AppContainer", lambda _window: _raise(error))
    monkeypatch.setattr(app_main, "IS_DEVELOPMENT", True)
    monkeypatch.setattr(app_main, "_emergency_log", emergency_log)

    with pytest.raises(RuntimeError) as raised:
        app_main.run()

    assert raised.value is error
    emergency_log.assert_called_once()


def test_pre_container_startup_failure_should_close_early_logger(qtbot, monkeypatch):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    error = RuntimeError("settings startup failed")
    log_util = MagicMock()
    log_util.configure.return_value = log_util
    emergency_log = MagicMock()
    monkeypatch.setattr(app_main, "QApplication", lambda _args: qapp)
    monkeypatch.setattr(app_main, "_load_application_icon", lambda: None)
    monkeypatch.setattr(app_main, "ensure_required_directories", lambda: None)
    monkeypatch.setattr(
        app_main, "LogUtil", SimpleNamespace(get_default=lambda: log_util)
    )
    monkeypatch.setattr(
        app_main,
        "SettingsState",
        SimpleNamespace(prepare_startup=lambda _log_util: _raise(error)),
    )
    monkeypatch.setattr(app_main, "IS_DEVELOPMENT", True)
    monkeypatch.setattr(app_main, "_emergency_log", emergency_log)

    with pytest.raises(RuntimeError) as raised:
        app_main.run()

    assert raised.value is error
    log_util.close.assert_called_once_with()
    emergency_log.assert_called_once()
