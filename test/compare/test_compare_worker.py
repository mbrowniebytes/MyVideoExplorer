"""Tests for CompareWorker — background comparison task."""

from __future__ import annotations

from pathlib import Path
from threading import Event

import pytest

from MyVideoExplorer.compare import compare_worker
from MyVideoExplorer.compare.compare_worker import CompareWorker


class TestCompareWorker:
    """Test CompareWorker signal emission and execution."""

    @pytest.fixture(autouse=True)
    def _app(self, qapp):
        """Ensure a QApplication exists for QThread."""
        return qapp

    def test_worker_should_finish_with_count_progress_and_no_failures(
        self, local_test_db, compare_test_db, qtbot
    ):
        progress_messages = []

        worker = CompareWorker(
            local_db_path=Path(local_test_db),
            compare_db_path=Path(compare_test_db),
        )

        worker.progress.connect(
            lambda current, total, msg: progress_messages.append(msg)
        )

        with qtbot.waitSignal(worker.finished, timeout=10000):
            worker.start()

        assert worker.result_count is not None
        assert worker.result_count > 0
        assert worker.error is None
        assert len(progress_messages) >= 2
        assert "Loading local database" in progress_messages[0]
        assert "Comparison complete" in progress_messages[-1]

    def test_worker_should_emit_failed_on_bad_db(self, tmp_path, qtbot):
        bad_path = tmp_path / "nonexistent.db"
        worker = CompareWorker(
            local_db_path=bad_path,
            compare_db_path=bad_path,
        )

        with qtbot.waitSignal(worker.finished, timeout=5000):
            worker.start()

        assert worker.error is not None
        assert worker.result_count is None

    def test_worker_cancel_should_stop_a_running_comparison(self, monkeypatch):
        started = Event()
        release = Event()

        class DelayedCompareService:
            def run_comparison(
                self, local_db_path, compare_db_path, cancel_requested=None
            ):
                started.set()
                if cancel_requested is None:
                    release.wait(5)
                else:
                    while not cancel_requested():
                        Event().wait(0.01)
                return 0

        monkeypatch.setattr(compare_worker, "CompareService", DelayedCompareService)
        worker = CompareWorker(Path("local.db"), Path("compare.db"))

        try:
            worker.start()
            assert started.wait(2)
            worker.cancel()
        finally:
            release.set()
            assert worker.wait(5000)

        assert worker.was_cancelled
