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


def test_app_container_close_should_cancel_retained_comparison_workers():
    container = AppContainer.__new__(AppContainer)

    with patch(
        "MyVideoExplorer.app.app_container.cancel_active_compare_workers",
        return_value=(MagicMock(),),
    ) as cancel_comparisons:
        with pytest.raises(
            RuntimeError,
            match=r"1 comparison worker\(s\) exceeded shutdown timeout",
        ):
            container.close_compare_workers()

    cancel_comparisons.assert_called_once_with()


def test_app_container_close_should_report_overdue_filesystem_tasks():
    container = AppContainer.__new__(AppContainer)
    file_util = MagicMock()
    file_util.close.return_value = (MagicMock(),)
    container.file_util = file_util

    with pytest.raises(
        RuntimeError,
        match=r"1 filesystem task\(s\) exceeded shutdown timeout",
    ):
        container.close_scan_workers()

    file_util.close.assert_called_once_with()


def test_app_container_close_should_report_overdue_image_workers():
    container = AppContainer.__new__(AppContainer)
    image_list = MagicMock()
    image_list.close_image_scans.return_value = (MagicMock(),)
    container.image_list = image_list

    with pytest.raises(
        RuntimeError,
        match=r"1 image worker\(s\) exceeded shutdown timeout",
    ):
        container.close_image_workers()

    image_list.close_image_scans.assert_called_once_with()


@pytest.mark.parametrize(
    ("component_attr", "drain_method", "close_method", "timeout_message"),
    [
        (
            "file_list",
            "shutdown",
            "close_file_list_workers",
            "File-list worker exceeded shutdown timeout",
        ),
        (
            "folder_list",
            "close_accessibility_checks",
            "close_folder_list_accessibility_checks",
            "Folder-list accessibility checks exceeded shutdown timeout",
        ),
        (
            "media_info",
            "shutdown_nfo_workers",
            "close_media_info_workers",
            "NFO parse worker exceeded shutdown timeout",
        ),
    ],
)
def test_app_container_close_should_drain_workers_or_report_timeout(
    component_attr, drain_method, close_method, timeout_message
):
    container = AppContainer.__new__(AppContainer)
    component = MagicMock()
    drain = getattr(component, drain_method)
    setattr(container, component_attr, component)

    drain.return_value = True
    getattr(container, close_method)()
    drain.assert_called_once_with()

    drain.return_value = False
    with pytest.raises(RuntimeError, match=timeout_message):
        getattr(container, close_method)()
    assert drain.call_count == 2


def test_app_container_close_should_cancel_image_scans():
    container = AppContainer.__new__(AppContainer)
    container._closed = False
    container.close_scan_workers = MagicMock()
    container.close_filter_query_worker = MagicMock()
    container.close_operation_workers = MagicMock()
    container.image_list = MagicMock()

    container.close()

    container.image_list.close_image_scans.assert_called_once_with()
