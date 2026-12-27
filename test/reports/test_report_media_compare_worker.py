from __future__ import annotations

import threading
import time
from pathlib import Path

import duckdb
import pytest
from PySide6.QtWidgets import QApplication

from MyVideoExplorer.compare.compare_result_schema import (
    COMPARE_RESULT_COLUMNS,
    CREATE_COMPARE_RESULTS_SQL,
    INSERT_COMPARE_RESULTS_SQL,
)
from MyVideoExplorer.reports import report_media_compare_worker as report_worker_module
from MyVideoExplorer.reports.report_media_compare import (
    ReportExportCancelled,
    write_media_compare_report,
)
from MyVideoExplorer.reports.report_media_compare_worker import (
    MediaCompareReportWorker,
    cancel_active_media_compare_reports,
)


@pytest.fixture(autouse=True)
def _app():
    if not QApplication.instance():
        QApplication.instance()


def test_worker_emits_completion_after_writing_report(tmp_path: Path, qtbot):
    database_path = tmp_path / "compare.duckdb"
    connection = duckdb.connect(str(database_path))
    connection.execute(CREATE_COMPARE_RESULTS_SQL)
    connection.close()
    report_path = tmp_path / "report.csv"
    worker = MediaCompareReportWorker(database_path, report_path)

    with qtbot.waitSignal(worker.completed, timeout=5000):
        worker.start()

    assert report_path.exists()
    assert report_path.read_text(encoding="utf-8").startswith("#,Title (Local/Compare)")


def test_worker_emits_failure_without_creating_report(tmp_path: Path, qtbot):
    database_path = tmp_path / "invalid.duckdb"
    connection = duckdb.connect(str(database_path))
    connection.close()
    report_path = tmp_path / "report.csv"
    worker = MediaCompareReportWorker(database_path, report_path)
    errors: list[str] = []
    worker.failed.connect(errors.append)

    with qtbot.waitSignal(worker.failed, timeout=5000):
        worker.start()

    assert errors
    assert not report_path.exists()


def test_cancelled_report_preserves_destination_and_removes_temporary_file(
    tmp_path: Path,
):
    database_path = tmp_path / "compare.duckdb"
    connection = duckdb.connect(str(database_path))
    connection.execute(CREATE_COMPARE_RESULTS_SQL)
    rows = []
    for row_id in range(1, 4):
        row = dict.fromkeys(COMPARE_RESULT_COLUMNS)
        row.update(
            {
                "row_id": row_id,
                "compare_file_path": f"/compare/{row_id}.mkv",
                "compare_title": f"Compare {row_id}",
                "match_score": 80,
                "status": "missing",
                "confidence": 0.9,
            }
        )
        rows.append([row[column] for column in COMPARE_RESULT_COLUMNS])
    connection.executemany(INSERT_COMPARE_RESULTS_SQL, rows)
    connection.close()

    report_path = tmp_path / "report.csv"
    report_path.write_text("existing destination", encoding="utf-8")
    checks = 0

    def cancel_after_first_batch() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 4

    with pytest.raises(ReportExportCancelled):
        write_media_compare_report(
            database_path,
            report_path,
            cancel_requested=cancel_after_first_batch,
        )

    assert report_path.read_text(encoding="utf-8") == "existing destination"
    assert list(tmp_path.glob(".report.csv.*.tmp")) == []


def test_shutdown_cancels_retained_report_worker(monkeypatch, tmp_path: Path):
    started = threading.Event()

    def wait_for_cancellation(_database_path, _destination_path, *, cancel_requested):
        started.set()
        while not cancel_requested():
            time.sleep(0.005)
        raise ReportExportCancelled

    monkeypatch.setattr(
        report_worker_module, "write_media_compare_report", wait_for_cancellation
    )
    worker = MediaCompareReportWorker(
        tmp_path / "compare.duckdb", tmp_path / "report.csv"
    )
    worker.retain_until_finished()
    worker.start()

    assert started.wait(timeout=1)
    overdue = cancel_active_media_compare_reports(timeout_ms=1000)
    worker.wait(1000)

    assert overdue == ()
    assert worker.was_cancelled
    assert worker.error is None
