from __future__ import annotations

import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

from PySide6.QtCore import QThread

from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_worker import FileScanFailure


def test_async_scan_should_deliver_results_on_requesting_thread(qtbot, tmp_path):
    (tmp_path / "movie.mkv").touch()
    file_util = FileUtil(MagicMock())
    callbacks: list[tuple[list, int]] = []
    requesting_thread = threading.get_ident()

    file_util.get_files_from_path_async(
        str(tmp_path),
        on_complete=lambda items: callbacks.append((items, threading.get_ident())),
    )

    qtbot.waitUntil(lambda: bool(callbacks), timeout=5000)

    assert callbacks[0][0][0].name == "movie.mkv"
    assert callbacks[0][1] == requesting_thread
    assert file_util.active_tasks == []


def test_forgetting_scan_task_should_compare_qthread_by_identity():
    class _EqualitySensitiveThread(QThread):
        def __eq__(self, _other):
            raise AssertionError("QThread wrappers should not be compared for equality")

    file_util = FileUtil(MagicMock())
    thread = _EqualitySensitiveThread()
    file_util.active_tasks.append({"thread": thread})

    file_util._forget_scan_task(thread)

    assert file_util.active_tasks == []


def test_async_scan_should_report_directory_errors_with_partial_results(
    qtbot, tmp_path, monkeypatch
):
    (tmp_path / "included.mkv").touch()
    unreadable = tmp_path / "unreadable"
    unreadable.mkdir()
    file_util = FileUtil(MagicMock())
    original_scan = file_util._scan_directory

    def scan_with_error(path: Path):
        if path == unreadable:
            raise PermissionError("access denied")
        return original_scan(path)

    monkeypatch.setattr(file_util, "_scan_directory", scan_with_error)
    failures: list[FileScanFailure] = []
    successes = []

    file_util.get_files_from_path_async(
        str(tmp_path),
        on_complete=successes.append,
        on_error=failures.append,
    )

    qtbot.waitUntil(lambda: bool(failures), timeout=5000)

    failure = failures[0]
    assert "access denied" in str(failure)
    assert str(unreadable) in {issue.path for issue in failure.issues}
    assert {item.name for item in failure.partial_items} == {
        "included.mkv",
        "unreadable",
    }
    assert successes == []
    assert file_util.active_tasks == []


def test_async_scan_should_report_unexpected_worker_errors_and_clean_up(
    qtbot, tmp_path, monkeypatch
):
    file_util = FileUtil(MagicMock())
    monkeypatch.setattr(
        file_util,
        "_scan_directory",
        lambda _path: (_ for _ in ()).throw(RuntimeError("unexpected failure")),
    )
    failures: list[FileScanFailure] = []
    successes = []

    file_util.get_files_from_path_async(
        str(tmp_path),
        on_complete=successes.append,
        on_error=failures.append,
    )

    qtbot.waitUntil(lambda: bool(failures), timeout=5000)

    assert "unexpected failure" in str(failures[0])
    assert successes == []
    assert file_util.active_tasks == []


def test_async_scans_should_not_serialize_directory_io(qtbot, tmp_path, monkeypatch):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "one.mkv").touch()
    (second / "two.mkv").touch()
    file_util = FileUtil(MagicMock())
    original_scan = file_util._scan_directory
    state_lock = threading.Lock()
    active_scans = 0
    maximum_active_scans = 0

    def synchronized_scan(path: Path):
        nonlocal active_scans, maximum_active_scans
        with state_lock:
            active_scans += 1
            maximum_active_scans = max(maximum_active_scans, active_scans)
        try:
            time.sleep(0.05)
            return original_scan(path)
        finally:
            with state_lock:
                active_scans -= 1

    monkeypatch.setattr(file_util, "_scan_directory", synchronized_scan)
    results: list[list] = []
    failures: list[FileScanFailure] = []

    for path in (first, second):
        file_util.get_files_from_path_async(
            str(path), on_complete=results.append, on_error=failures.append
        )

    try:
        qtbot.waitUntil(lambda: len(results) + len(failures) == 2, timeout=5000)

        assert failures == []
        assert {items[0].name for items in results} == {"one.mkv", "two.mkv"}
        assert maximum_active_scans == 2
        assert file_util.active_tasks == []
    finally:
        file_util.close()


def test_closing_file_util_should_cancel_and_join_active_scans(tmp_path):
    for index in range(20):
        (tmp_path / f"{index}.mkv").touch()
    file_util = FileUtil(MagicMock(), scan_delay_seconds=0.01)
    completed = []
    cancelled = []
    file_util.get_files_from_path_async(
        str(tmp_path),
        on_complete=completed.append,
        on_cancelled=lambda: cancelled.append(True),
    )

    file_util.close()

    assert file_util.active_tasks == []
    assert completed == []
    assert cancelled == []


def test_cancelled_async_scan_should_report_cancellation_without_partial_success(
    qtbot, tmp_path
):
    for index in range(20):
        (tmp_path / f"{index}.mkv").touch()
    file_util = FileUtil(MagicMock(), scan_delay_seconds=0.01)
    completed = []
    cancelled = []
    handle = file_util.get_files_from_path_async(
        str(tmp_path),
        on_complete=completed.append,
        on_cancelled=lambda: cancelled.append(True),
    )
    handle.cancel()

    try:
        qtbot.waitUntil(lambda: bool(cancelled), timeout=5000)

        assert completed == []
        assert cancelled == [True]
        assert file_util.active_tasks == []
    finally:
        file_util.close()
