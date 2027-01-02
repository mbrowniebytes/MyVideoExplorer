from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from PySide6.QtCore import QThread, QTimer

from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_util import FileUtil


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


def test_forgetting_filesystem_task_should_compare_qthread_by_identity():
    class _EqualitySensitiveThread(QThread):
        def __eq__(self, _other):
            raise AssertionError("QThread wrappers should not be compared for equality")

    file_util = FileUtil(MagicMock())
    thread = _EqualitySensitiveThread()
    file_util.active_tasks.append({"thread": thread})

    file_util._forget_task(thread)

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


def test_closing_file_util_should_report_overdue_thread():
    file_util = FileUtil(MagicMock())
    handle = MagicMock()
    dispatcher = MagicMock()
    thread = MagicMock()
    thread.isRunning.return_value = True
    thread.wait.return_value = False
    file_util.active_tasks.append(
        {
            "thread": thread,
            "worker": MagicMock(),
            "dispatcher": dispatcher,
            "handle": handle,
        }
    )

    overdue = file_util.close()

    handle.cancel.assert_called_once_with()
    dispatcher.dispatch.assert_not_called()
    assert overdue == (thread,)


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


def test_async_root_validation_should_separate_results_and_probe_issues(
    qtbot, tmp_path, monkeypatch
):
    valid = tmp_path / "valid"
    valid.mkdir()
    denied = tmp_path / "denied"
    denied.mkdir()
    missing = tmp_path / "missing"
    file_util = FileUtil(MagicMock())
    original_probe = file_util._is_media_root
    denied_path = file_util.path_utils.normalize_path(denied)

    def probe(path: str) -> bool:
        if path == denied_path:
            raise PermissionError("access denied")
        return original_probe(path)

    monkeypatch.setattr(file_util, "_is_media_root", probe)
    callbacks: list[tuple[Any, int]] = []
    requesting_thread = threading.get_ident()

    try:
        file_util.validate_media_roots_async(
            [str(valid), str(missing), str(denied)],
            on_complete=lambda result: callbacks.append(
                (result, threading.get_ident())
            ),
        )

        qtbot.waitUntil(lambda: bool(callbacks), timeout=5000)

        result, callback_thread = callbacks[0]
        assert result.valid_roots == (file_util.path_utils.normalize_path(valid),)
        assert result.invalid_roots == (
            file_util.path_utils.normalize_path(missing),
            denied_path,
        )
        assert [(issue.path, issue.message) for issue in result.issues] == [
            (denied_path, "access denied")
        ]
        assert callback_thread == requesting_thread
        assert file_util.active_tasks == []
    finally:
        file_util.close()


def test_async_root_validation_should_keep_empty_input_distinct(qtbot):
    file_util = FileUtil(MagicMock())
    results = []

    try:
        file_util.validate_media_roots_async([], on_complete=results.append)

        qtbot.waitUntil(lambda: bool(results), timeout=5000)

        assert results[0].valid_roots == ()
        assert results[0].invalid_roots == ()
        assert results[0].issues == ()
        assert file_util.active_tasks == []
    finally:
        file_util.close()


def test_async_root_validation_should_keep_ui_responsive_for_delayed_probe(
    qtbot, tmp_path, monkeypatch
):
    file_util = FileUtil(MagicMock())
    original_probe = file_util._is_media_root
    callbacks: list[tuple[Any, int]] = []
    ticks = [0]
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.__setitem__(0, ticks[0] + 1))
    timer.start(5)
    requesting_thread = threading.get_ident()

    def delayed_probe(path: str) -> bool:
        time.sleep(0.05)
        return original_probe(path)

    monkeypatch.setattr(file_util, "_is_media_root", delayed_probe)

    try:
        file_util.validate_media_roots_async(
            [str(tmp_path)],
            on_complete=lambda result: callbacks.append(
                (result, threading.get_ident())
            ),
        )

        qtbot.waitUntil(lambda: bool(callbacks), timeout=5000)

        assert ticks[0] > 0
        assert callbacks[0][1] == requesting_thread
        assert file_util.active_tasks == []
    finally:
        timer.stop()
        file_util.close()


def test_cancelled_root_validation_should_stop_between_roots(
    qtbot, tmp_path, monkeypatch
):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    file_util = FileUtil(MagicMock())
    original_probe = file_util._is_media_root
    first_path = file_util.path_utils.normalize_path(first)
    entered_probe = threading.Event()
    release_probe = threading.Event()
    probed_paths: list[str] = []
    completed = []
    cancelled = []

    def delayed_probe(path: str) -> bool:
        probed_paths.append(path)
        if path == first_path:
            entered_probe.set()
            release_probe.wait(timeout=5)
        return original_probe(path)

    monkeypatch.setattr(file_util, "_is_media_root", delayed_probe)

    try:
        handle = file_util.validate_media_roots_async(
            [str(first), str(second)],
            on_complete=completed.append,
            on_cancelled=lambda: cancelled.append(True),
        )
        assert entered_probe.wait(timeout=5)
        handle.cancel()
        release_probe.set()

        qtbot.waitUntil(lambda: bool(cancelled), timeout=5000)

        assert probed_paths == [first_path]
        assert completed == []
        assert cancelled == [True]
        assert file_util.active_tasks == []
    finally:
        release_probe.set()
        file_util.close()


def test_failed_root_validation_should_report_error_and_clean_up(
    qtbot, tmp_path, monkeypatch
):
    file_util = FileUtil(MagicMock())
    failures: list[Exception] = []

    def fail_validation(_paths, _handle):
        raise RuntimeError("unexpected validation failure")

    monkeypatch.setattr(file_util, "_validate_media_roots", fail_validation)

    try:
        file_util.validate_media_roots_async([str(tmp_path)], on_error=failures.append)

        qtbot.waitUntil(lambda: bool(failures), timeout=5000)

        assert "unexpected validation failure" in str(failures[0])
        assert file_util.active_tasks == []
    finally:
        file_util.close()


def test_closing_file_util_should_cancel_and_join_root_validation(
    tmp_path, monkeypatch
):
    file_util = FileUtil(MagicMock())
    entered_probe = threading.Event()
    release_probe = threading.Event()
    completed = []
    cancelled = []

    def delayed_probe(_path: str) -> bool:
        entered_probe.set()
        release_probe.wait(timeout=5)
        return True

    monkeypatch.setattr(file_util, "_is_media_root", delayed_probe)
    file_util.validate_media_roots_async(
        [str(tmp_path)],
        on_complete=completed.append,
        on_cancelled=lambda: cancelled.append(True),
    )
    assert entered_probe.wait(timeout=5)
    release_timer = threading.Timer(0.05, release_probe.set)
    release_timer.start()

    file_util.close()
    release_timer.join()

    assert file_util.active_tasks == []
    assert completed == []
    assert cancelled == []
