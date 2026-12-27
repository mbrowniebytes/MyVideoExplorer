from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.app.app import App
from MyVideoExplorer.app.app_container import AppContainer


def test_app_close_should_close_owned_resources_only_once():
    app = App.__new__(App)
    app._closed = False
    app.container = MagicMock()
    app.state_handler = MagicMock()

    app.close()
    app.close()

    app.container.close.assert_called_once_with()
    app.state_handler.close.assert_called_once_with()


def test_app_close_should_attempt_state_cleanup_when_container_close_fails():
    app = App.__new__(App)
    app._closed = False
    app.container = MagicMock()
    app.container.close.side_effect = RuntimeError("worker cleanup failed")
    app.state_handler = MagicMock()

    with pytest.raises(ExceptionGroup, match="Failed to close application resources"):
        app.close()

    app.state_handler.close.assert_called_once_with()


def test_app_container_close_should_report_settings_workers_that_time_out():
    container = AppContainer.__new__(AppContainer)

    with patch(
        "MyVideoExplorer.app.app_container.interrupt_background_workers",
        return_value=(MagicMock(),),
    ):
        with pytest.raises(
            RuntimeError,
            match="1 settings worker\\(s\\) exceeded shutdown timeout",
        ):
            container.close_settings_workers()


def test_app_container_close_should_cancel_retained_report_workers():
    container = AppContainer.__new__(AppContainer)

    with patch(
        "MyVideoExplorer.app.app_container.cancel_active_media_compare_reports",
        return_value=(),
    ) as cancel_reports:
        container.close_report_workers()

    cancel_reports.assert_called_once_with()
