from __future__ import annotations

import logging

import pytest

from MyVideoExplorer.utils import log_util as log_util_module
from MyVideoExplorer.utils.log_util import DevelopmentConsoleHandler, LogUtil


@pytest.fixture(autouse=True)
def clean_root_logger():
    root_logger = logging.getLogger()
    original_handlers = list(root_logger.handlers)
    root_logger.handlers.clear()
    yield
    root_logger.handlers.clear()
    root_logger.handlers.extend(original_handlers)


def test_development_config_should_add_one_console_handler(tmp_path, monkeypatch):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", True)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")

    configured = LogUtil().configure("debug")
    configured.configure("debug")

    console_handlers = [
        handler
        for handler in logging.getLogger().handlers
        if isinstance(handler, DevelopmentConsoleHandler)
    ]
    assert len(console_handlers) == 1
    assert console_handlers[0].level == logging.DEBUG


def test_production_config_should_not_add_console_handler(tmp_path, monkeypatch):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", False)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")

    LogUtil().configure("info")

    console_handlers = [
        handler
        for handler in logging.getLogger().handlers
        if isinstance(handler, logging.StreamHandler)
        and not isinstance(handler, logging.FileHandler)
        and getattr(handler, "_mve_console_handler", False)
    ]
    assert console_handlers == []
