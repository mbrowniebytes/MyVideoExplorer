from __future__ import annotations

from pathlib import Path

import duckdb
import pytest
from PySide6.QtWidgets import QApplication

from MyVideoExplorer.compare.compare_result_schema import CREATE_COMPARE_RESULTS_SQL
from MyVideoExplorer.reports.report_media_compare_worker import (
    MediaCompareReportWorker,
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
