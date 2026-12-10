from __future__ import annotations

from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import duckdb
import pytest
import shiboken6
from PySide6.QtCore import Signal
from PySide6.QtGui import QStandardItemModel

from MyVideoExplorer.compare import compare_tab, compare_worker
from MyVideoExplorer.compare.compare_result_schema import CREATE_COMPARE_RESULTS_SQL
from MyVideoExplorer.compare.compare_tab import CompareTab
from MyVideoExplorer.compare.compare_worker import _ACTIVE_COMPARE_WORKERS
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState


class StubCompareTableModel(QStandardItemModel):
    query_error_changed = Signal(str)
    page_loaded_changed = Signal()

    @property
    def query_error(self) -> str:
        return ""


@pytest.fixture
def compare_tab_widget(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    compare_dir = tmp_path / "tmp"
    compare_dir.mkdir()
    (compare_dir / "compare_one.db").touch()
    (compare_dir / "compare_two.db").touch()

    state = cast(
        SettingsState,
        SimpleNamespace(
            media_configs=[
                {"label": "Local one", "path": "D:/one", "db_path": Path("one.db")},
                {"label": "Local two", "path": "D:/two", "db_path": Path("two.db")},
            ],
            get_db_path=lambda config: config["db_path"],
        ),
    )
    widget = CompareTab(state, MagicMock(), MagicMock(), LangEn())
    widget._local_db_combo.setCurrentIndex(1)
    widget._compare_db_combo.setCurrentIndex(1)
    return widget


def test_compare_controls_should_show_updated_labels_and_tooltip(
    compare_tab_widget, qtbot
):
    qtbot.addWidget(compare_tab_widget)

    assert compare_tab_widget._compare_db_label.text() == "Compare Media:"
    assert (
        compare_tab_widget._compare_db_combo.placeholderText() == "Load Media DB first"
    )
    assert compare_tab_widget._compare_db_combo.toolTip() == (
        "Load a Media DB file to compare against.\n"
        "Media DBs are in the db/ folder where you installed the app."
    )
    assert compare_tab_widget._local_db_label.text() == "Local Media:"
    assert (
        compare_tab_widget._local_db_combo.placeholderText() == "Select local Media DB"
    )


def test_import_failure_should_show_error_without_registering_database(
    compare_tab_widget, tmp_path, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    source = tmp_path / "broken.db"
    source.touch()
    dialog = MagicMock()
    dialog.getOpenFileName.return_value = (str(source), "")
    monkeypatch.setattr(compare_tab, "QFileDialog", dialog)

    class FailingCompareService:
        def __init__(self, _path):
            pass

        def import_compare_db(self, _path, _name):
            raise RuntimeError("copy failed")

    monkeypatch.setattr(compare_tab, "CompareService", FailingCompareService)

    compare_tab_widget._on_import_db()

    assert "broken" not in compare_tab_widget._compare_dbs
    assert not compare_tab_widget._query_error_label.isHidden()
    assert "copy failed" in compare_tab_widget._query_error_label.text()


def test_compare_job_while_running_should_preserve_paths_and_reject_overlap(
    compare_tab_widget, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    calls = []
    started = Event()
    release = Event()

    class DelayedCompareService:
        def run_comparison(self, local_db_path, compare_db_path):
            calls.append((local_db_path, compare_db_path))
            started.set()
            release.wait(5)
            return len(calls)

    model_paths = []

    def create_model(path, parent):
        model_paths.append(path)
        return StubCompareTableModel(parent)

    monkeypatch.setattr(compare_worker, "CompareService", DelayedCompareService)
    monkeypatch.setattr(compare_tab, "CompareTableModel", create_model)
    monkeypatch.setattr(compare_tab_widget, "_update_pagination", lambda: None)

    first_local_path = Path("one.db")
    first_compare_path = Path("tmp/compare_one.db")
    compare_tab_widget._on_compare()
    first_worker = compare_tab_widget._worker
    assert first_worker is not None
    assert started.wait(2)
    second_worker = None

    try:
        compare_tab_widget._local_db_combo.setCurrentIndex(2)
        compare_tab_widget._compare_db_combo.setCurrentIndex(2)
        button_enabled_while_running = compare_tab_widget._compare_btn.isEnabled()

        compare_tab_widget._on_compare()
        only_one_worker = compare_tab_widget._worker is first_worker
        second_worker = compare_tab_widget._worker
    finally:
        release.set()
        first_worker.wait(5000)
        if second_worker is not None and second_worker is not first_worker:
            second_worker.wait(5000)

    qtbot.wait(20)

    assert not button_enabled_while_running
    assert only_one_worker
    assert calls == [(first_local_path, first_compare_path)]
    assert model_paths == [first_compare_path]
    assert compare_tab_widget._worker is None
    assert compare_tab_widget._compare_btn.isEnabled()

    second_local_path = Path("two.db")
    second_compare_path = Path("tmp/compare_two.db")
    compare_tab_widget._on_compare()
    qtbot.waitUntil(lambda: compare_tab_widget._worker is None, timeout=5000)

    assert calls == [
        (first_local_path, first_compare_path),
        (second_local_path, second_compare_path),
    ]
    assert model_paths == [first_compare_path, second_compare_path]


def test_compare_job_when_tab_closes_should_retain_worker_until_finished(
    compare_tab_widget, monkeypatch, qtbot
):
    started = Event()
    release = Event()

    class DelayedCompareService:
        def run_comparison(self, local_db_path, compare_db_path):
            started.set()
            release.wait(5)
            return 1

    monkeypatch.setattr(compare_worker, "CompareService", DelayedCompareService)

    compare_tab_widget._on_compare()
    worker = compare_tab_widget._worker
    assert worker is not None
    assert started.wait(2)
    assert worker in _ACTIVE_COMPARE_WORKERS

    compare_tab_widget.deleteLater()
    qtbot.waitUntil(lambda: not shiboken6.isValid(compare_tab_widget), timeout=5000)
    assert worker.isRunning()
    assert worker in _ACTIVE_COMPARE_WORKERS

    release.set()
    qtbot.waitUntil(lambda: worker not in _ACTIVE_COMPARE_WORKERS, timeout=5000)


def test_compare_job_after_failure_should_restore_controls_and_allow_retry(
    compare_tab_widget, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    calls = []

    class RetryCompareService:
        def run_comparison(self, local_db_path, compare_db_path):
            calls.append((local_db_path, compare_db_path))
            if len(calls) == 1:
                raise RuntimeError("comparison failed")
            return 1

    model_paths = []

    def create_model(path, parent):
        model_paths.append(path)
        return StubCompareTableModel(parent)

    monkeypatch.setattr(compare_worker, "CompareService", RetryCompareService)
    monkeypatch.setattr(compare_tab, "CompareTableModel", create_model)
    monkeypatch.setattr(compare_tab_widget, "_update_pagination", lambda: None)

    compare_path = Path("tmp/compare_one.db")
    compare_tab_widget._on_compare()
    qtbot.waitUntil(lambda: compare_tab_widget._worker is None, timeout=5000)

    assert compare_tab_widget._local_db_combo.isEnabled()
    assert compare_tab_widget._compare_db_combo.isEnabled()
    assert compare_tab_widget._compare_btn.isEnabled()
    assert compare_tab_widget.log_util.error.call_args.args[0].endswith(
        "Comparison failed: comparison failed"
    )

    compare_tab_widget._on_compare()
    qtbot.waitUntil(lambda: compare_tab_widget._worker is None, timeout=5000)

    assert calls == [(Path("one.db"), compare_path), (Path("one.db"), compare_path)]
    assert model_paths == [compare_path]


def test_compare_query_failure_should_show_actionable_error_and_clear_on_recovery(
    compare_tab_widget, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)

    class EmptyComparisonService:
        def run_comparison(self, local_db_path, compare_db_path):
            return 0

    monkeypatch.setattr(compare_worker, "CompareService", EmptyComparisonService)

    compare_path = Path("tmp/compare_one.db")
    compare_tab_widget._on_compare()
    qtbot.waitUntil(lambda: compare_tab_widget._worker is None, timeout=5000)

    error_label = compare_tab_widget._query_error_label
    qtbot.waitUntil(lambda: not error_label.isHidden(), timeout=5000)
    assert not error_label.isHidden()
    assert "valid" in error_label.text()
    assert "compare_results" in error_label.text()

    compare_path.unlink()
    connection = duckdb.connect(str(compare_path))
    connection.execute(CREATE_COMPARE_RESULTS_SQL)
    connection.close()

    assert compare_tab_widget._model is not None
    compare_tab_widget._model.set_search_query("")
    qtbot.waitUntil(
        lambda: (
            compare_tab_widget._model is not None
            and compare_tab_widget._model.query_error == ""
        ),
        timeout=5000,
    )

    assert error_label.isHidden()
    assert error_label.text() == ""
