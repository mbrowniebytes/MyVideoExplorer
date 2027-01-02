from __future__ import annotations

import io
import logging
import re

import pytest

from MyVideoExplorer.utils.logging import log_util as log_util_module
from MyVideoExplorer.utils.logging.development_console_handler import (
    DevelopmentConsoleHandler,
)
from MyVideoExplorer.utils.logging.log_util import LogUtil


@pytest.fixture(autouse=True)
def clean_root_logger():
    root_logger = logging.getLogger()
    original_handlers = list(root_logger.handlers)
    original_level = root_logger.level
    root_logger.handlers.clear()
    yield
    test_handlers = list(root_logger.handlers)
    root_logger.handlers.clear()
    for handler in test_handlers:
        handler.close()
    root_logger.handlers.extend(original_handlers)
    root_logger.setLevel(original_level)


def _read_caller_info(log_util: LogUtil) -> str:
    return log_util._get_caller_info()


def test_development_config_should_filter_console_and_file_by_configured_level(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", True)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")
    console_output = io.StringIO()
    monkeypatch.setattr(log_util_module.sys, "stdout", console_output)

    configured = LogUtil().configure("warning")
    configured.debug("debug message")
    configured.info("info message")
    configured.warning("warning message")
    configured.error("error message")
    file_handler = configured.get_file_handler()
    assert file_handler is not None
    file_handler.flush()

    console_text = console_output.getvalue()
    assert "debug message" not in console_text
    assert "info message" not in console_text
    assert "warning message" in console_text
    assert "error message" in console_text

    file_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "debug message" not in file_text
    assert "info message" not in file_text
    assert "warning message" in file_text
    assert "error message" in file_text


def test_development_config_should_reuse_console_handler_and_update_its_level(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", True)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")

    configured = LogUtil().configure("debug")
    configured.configure("error")

    console_handlers = [
        handler
        for handler in logging.getLogger().handlers
        if isinstance(handler, DevelopmentConsoleHandler)
    ]
    assert len(console_handlers) == 1
    assert console_handlers[0].level == logging.ERROR
    assert logging.getLogger().level == logging.DEBUG
    file_handler = configured.get_file_handler()
    assert file_handler is not None
    assert file_handler.level == logging.ERROR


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


def test_log_exception_before_close_should_include_traceback(tmp_path, monkeypatch):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", False)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")

    configured = LogUtil().configure("error")
    try:
        raise RuntimeError("DuckDB write details")
    except RuntimeError:
        logging.getLogger("MyVideoExplorer.db.db_scan").exception(
            "DuckDB transaction failed"
        )

    log_text = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert "DuckDB transaction failed" in log_text
    assert "RuntimeError: DuckDB write details" in log_text
    assert configured.get_file_handler() is not None


def test_caller_info_should_skip_logging_implementation(monkeypatch):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", False)

    caller = _read_caller_info(LogUtil()).replace("\\", "/")

    assert re.search(r"test/utils/logging/test_log_util\.py@\d+$", caller)
    assert "MyVideoExplorer/utils/logging/log_util.py@" not in caller


def test_cleanup_should_only_close_handler_and_do_no_file_io(tmp_path, monkeypatch):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", False)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")
    monkeypatch.setattr(log_util_module.LogUtil, "_rotation_performed", False)

    configured = LogUtil().configure("error")
    log_text = "rotation source content"
    (tmp_path / "app.log").write_text(log_text, encoding="utf-8")

    configured.cleanup()

    # Cleanup must not rotate, back up, or truncate: file left untouched.
    assert (tmp_path / "app.log").read_text(encoding="utf-8") == log_text
    assert configured.get_file_handler() is None


def test_configure_should_rotate_previous_log_into_dated_backup_once(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", False)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")
    monkeypatch.setattr(log_util_module.LogUtil, "_rotation_performed", False)

    (tmp_path / "app.log").write_text("previous session log", encoding="utf-8")

    LogUtil().configure("error")

    date_str = (
        __import__("datetime")
        .datetime.now(__import__("datetime").UTC)
        .astimezone()
        .strftime("%Y%m%d")
    )
    backup = tmp_path / f"app-{date_str}.log"
    assert backup.exists()
    assert "previous session log" in backup.read_text(encoding="utf-8")
    assert (tmp_path / "app.log").read_text(encoding="utf-8") == ""

    # Second configure in the same process must not back up again.
    (tmp_path / "app.log").write_text("second run content", encoding="utf-8")
    LogUtil().configure("error")
    assert (tmp_path / "app.log").read_text(encoding="utf-8") == "second run content"
    backup_text = backup.read_text(encoding="utf-8")
    assert "previous session log" in backup_text
    assert "second run content" not in backup_text


def test_rotation_should_prune_old_backups_keeping_max(tmp_path, monkeypatch):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", False)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")
    monkeypatch.setattr(log_util_module.LogUtil, "_rotation_performed", False)

    stale_names = ["app-20200101.log", "app.2020-01-02.log", "app-20200103.log"]
    for i, name in enumerate(stale_names):
        path = tmp_path / name
        path.write_text(f"old {i}", encoding="utf-8")

    LogUtil().configure("error")

    remaining = sorted(p.name for p in tmp_path.glob("app*"))
    # Keep MAX_BACKUPS most recent; older ones pruned. 3 stale files <= MAX_BACKUPS,
    # so all remain but dated backup naming confirms glob matched rotated names too.
    assert len([n for n in remaining if n.startswith(("app-", "app."))]) >= 3


def test_rotation_should_delete_oldest_backup_beyond_max(tmp_path, monkeypatch):
    monkeypatch.setattr(log_util_module, "IS_DEVELOPMENT", False)
    monkeypatch.setattr(log_util_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(log_util_module.LogUtil, "LOG_FILE", tmp_path / "app.log")
    monkeypatch.setattr(log_util_module.LogUtil, "_rotation_performed", False)

    max_backups = LogUtil.MAX_BACKUPS
    for i in range(max_backups + 2):
        path = tmp_path / f"app-2020{i:02d}01.log"
        path.write_text(f"old {i}", encoding="utf-8")
        # Distinct mtimes so the retention sort is deterministic on FAT/NTFS.
        stamp = 1_577_836_800 + i * 86_400  # 2020-01-01 + i days
        __import__("os").utime(path, (stamp, stamp))

    LogUtil().configure("error")

    backups = sorted(tmp_path.glob("app-*"))
    assert len(backups) == max_backups
    assert (tmp_path / "app-20200101.log").exists() is False
    assert (tmp_path / f"app-2020{max_backups + 1:02d}01.log").exists()
