from __future__ import annotations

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
from MyVideoExplorer.utils.file_util import FileUtil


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
