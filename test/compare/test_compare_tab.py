from __future__ import annotations

import csv
import re
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import duckdb
import pytest
import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QStandardItemModel
from PySide6.QtWidgets import QHBoxLayout, QLabel

from MyVideoExplorer.compare import (
    compare_db_import_worker,
    compare_tab,
    compare_worker,
)
from MyVideoExplorer.compare.compare_model import CompareTableModel
from MyVideoExplorer.compare.compare_result_schema import (
    COMPARE_RESULT_COLUMNS,
    CREATE_COMPARE_RESULTS_SQL,
    INSERT_COMPARE_RESULTS_SQL,
)
from MyVideoExplorer.compare.compare_tab import CompareTab
from MyVideoExplorer.compare.compare_worker import _ACTIVE_COMPARE_WORKERS
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class StubCompareTableModel(QStandardItemModel):
    query_error_changed = Signal(str)
    page_loaded_changed = Signal()

    @property
    def query_error(self) -> str:
        return ""

    def set_quality_weights(self, weights):
        self.quality_weights = weights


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


def _create_report_database(database_path: Path) -> None:
    connection = duckdb.connect(str(database_path))
    connection.execute(CREATE_COMPARE_RESULTS_SQL)
    for row_id, status, local_title, compare_title in (
        (1, "missing", None, "Missing result"),
        (2, "similar", "Other local", "Other compare"),
        (3, "match", "Match local", "Match result"),
    ):
        values = dict.fromkeys(COMPARE_RESULT_COLUMNS)
        values.update(
            {
                "row_id": row_id,
                "status": status,
                "match_score": 82,
                "confidence": 0.9,
            }
        )
        for side, title in (("local", local_title), ("compare", compare_title)):
            if title is None:
                continue
            values.update(
                {
                    f"{side}_file_path": f"/{side}/{row_id}.mkv",
                    f"{side}_title": title,
                    f"{side}_width": 1920,
                    f"{side}_height": 1080,
                    f"{side}_codec": "h264",
                    f"{side}_bitrate": 12_000_000,
                    f"{side}_audio_channels": 6,
                    f"{side}_audio_bitrate": 600_000,
                    f"{side}_has_subtitles": True,
                    f"{side}_file_size": 2_147_483_648,
                }
            )
        connection.execute(
            INSERT_COMPARE_RESULTS_SQL,
            [values[column] for column in COMPARE_RESULT_COLUMNS],
        )
    connection.close()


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
    assert compare_tab_widget._report_btn.text() == "Report"
    assert not compare_tab_widget._report_btn.isEnabled()


def test_compare_weight_controls_should_update_state_and_emit_changes(
    compare_tab_widget, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    emitted_weights = []
    compare_tab_widget.quality_weights_changed.connect(emitted_weights.append)

    assert {
        key: control.value()
        for key, control in compare_tab_widget._compare_weight_controls.items()
    } == {
        "bitrate": 25,
        "audio_channels": 15,
        "resolution": 25,
        "codec": 20,
        "file_size": 10,
        "subtitles": 5,
    }

    compare_tab_widget._compare_weight_controls["bitrate"].setValue(30)

    assert compare_tab_widget._state.compare_weights["bitrate"] == 30
    assert emitted_weights == [compare_tab_widget._state.compare_weights]


def test_compare_weights_header_should_show_help_tooltip_and_toggle_controls(
    compare_tab_widget, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    help_icon = compare_tab_widget._compare_weights_help_icon
    toggle_button = compare_tab_widget._compare_weights_toggle_button
    content = compare_tab_widget._compare_weights_content
    media_strings = compare_tab_widget.lang.ui.settings.media

    assert help_icon.text() == "?"
    assert help_icon.toolTip() == media_strings.compare_weights_help
    assert help_icon.accessibleName() == (
        media_strings.compare_weights_help_accessible_name
    )
    assert not any(
        label.text() == media_strings.compare_weights_help
        for label in compare_tab_widget.findChildren(QLabel)
    )
    assert content.isHidden()
    assert toggle_button.toolTip() == media_strings.compare_weights_expand
    assert toggle_button.isCheckable()
    assert toggle_button.isChecked()
    assert (
        toggle_button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    )
    assert toggle_button.iconSize() == QSize(16, 16)
    assert toggle_button.size().width() == 28
    assert toggle_button.size().height() == 28
    nfo_toggle_style = APP_THEME.toggle_button_qss("compare_weights_toggle")
    assert toggle_button.styleSheet().startswith(nfo_toggle_style)
    assert "QToolButton#compare_weights_toggle:hover" in toggle_button.styleSheet()
    assert "QToolButton#compare_weights_toggle:pressed" in toggle_button.styleSheet()
    hover_style = toggle_button.styleSheet().split(
        "QToolButton#compare_weights_toggle:hover,", maxsplit=1
    )[1]
    assert "background: transparent;" in hover_style
    assert "border: none;" in hover_style
    assert not toggle_button.icon().isNull()

    toggle_button.click()

    assert not content.isHidden()
    assert not toggle_button.isChecked()
    assert not help_icon.isHidden()
    assert not toggle_button.isHidden()
    assert toggle_button.toolTip() == media_strings.compare_weights_collapse
    assert not toggle_button.icon().isNull()

    toggle_button.click()

    assert content.isHidden()
    assert toggle_button.isChecked()
    assert toggle_button.toolTip() == media_strings.compare_weights_expand


def test_compare_weights_toggle_style_should_survive_theme_refresh(
    compare_tab_widget, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    toggle_button = compare_tab_widget._compare_weights_toggle_button

    APP_THEME.refresh_theme(compare_tab_widget)

    assert toggle_button.styleSheet().startswith(
        APP_THEME.toggle_button_qss(toggle_button.objectName())
    )
    assert (
        "QToolButton#compare_weights_toggle:hover,\n"
        "            QToolButton#compare_weights_toggle:checked:hover,\n"
        "            QToolButton#compare_weights_toggle:pressed {\n"
        "                background: transparent;\n"
        "                border: none;\n"
        "            }"
    ) in toggle_button.styleSheet()


def test_compare_weights_section_should_use_compact_spacing_and_font(
    compare_tab_widget, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    help_icon = compare_tab_widget._compare_weights_help_icon
    section = help_icon.parentWidget()
    section_layout = section.layout()
    content_layout = compare_tab_widget._compare_weights_content.layout()
    title_label = section_layout.itemAt(0).layout().itemAt(0).widget()
    first_control_group = content_layout.itemAt(0).widget()
    first_control_label = first_control_group.layout().itemAt(0).widget()

    margins = section_layout.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (
        6,
        4,
        6,
        4,
    )
    assert section_layout.spacing() == 4
    content_margins = content_layout.contentsMargins()
    assert (
        content_margins.left(),
        content_margins.top(),
        content_margins.right(),
        content_margins.bottom(),
    ) == (0, 0, 0, 0)
    expected_label_style = f"font-size: {max(1, APP_THEME.font_size - 1)}px;"
    assert title_label.styleSheet().startswith(APP_THEME.secondary_label_qss())
    assert expected_label_style in title_label.styleSheet()
    assert first_control_label.styleSheet() == expected_label_style
    assert first_control_group.layout().itemAt(1).widget().styleSheet() == ""


def test_compare_weight_controls_should_be_alphabetical_in_one_row(
    compare_tab_widget, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    controls_layout = compare_tab_widget._compare_weights_content.layout()

    assert isinstance(controls_layout, QHBoxLayout)
    control_groups = [
        controls_layout.itemAt(index).widget()
        for index in range(controls_layout.count())
    ]
    assert len(control_groups) == 6
    assert [group.layout().itemAt(0).widget().text() for group in control_groups] == [
        "Audio ch",
        "Bitrate",
        "Codec",
        "File size",
        "Resolution",
        "Subtitles",
    ]
    assert {group.layout().itemAt(1).widget() for group in control_groups} == set(
        compare_tab_widget._compare_weight_controls.values()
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

        def import_compare_db(self, _path, _name, cancel_requested=None):
            raise RuntimeError("copy failed")

    monkeypatch.setattr(
        compare_db_import_worker, "CompareService", FailingCompareService
    )

    compare_tab_widget._on_import_db()
    qtbot.waitUntil(lambda: compare_tab_widget._import_worker is None, timeout=1000)

    assert "broken" not in compare_tab_widget._compare_dbs
    assert not compare_tab_widget._query_error_label.isHidden()
    assert "copy failed" in compare_tab_widget._query_error_label.text()


def test_import_copy_should_keep_gui_event_loop_responsive(
    compare_tab_widget, tmp_path, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    source = tmp_path / "slow.db"
    source.touch()
    dialog = MagicMock()
    dialog.getOpenFileName.return_value = (str(source), "")
    monkeypatch.setattr(compare_tab, "QFileDialog", dialog)

    copy_started = Event()
    copy_finished = Event()
    release_copy = Event()
    dest = tmp_path / "tmp" / "compare_slow.db"

    class DelayedCompareService:
        def __init__(self, _path):
            pass

        def import_compare_db(self, _path, _name, cancel_requested=None):
            copy_started.set()
            release_copy.wait(1)
            copy_finished.set()
            return dest

    monkeypatch.setattr(
        compare_db_import_worker, "CompareService", DelayedCompareService
    )
    heartbeat_during_copy = []
    QTimer.singleShot(
        0, lambda: heartbeat_during_copy.append(not copy_finished.is_set())
    )

    try:
        compare_tab_widget._on_import_db()
        qtbot.waitUntil(copy_started.is_set, timeout=1000)
        qtbot.waitUntil(lambda: bool(heartbeat_during_copy), timeout=1000)
        assert heartbeat_during_copy == [True]
    finally:
        release_copy.set()

    qtbot.waitUntil(lambda: compare_tab_widget._import_worker is None, timeout=1000)
    assert compare_tab_widget._compare_dbs["slow"] == dest


def test_compare_tab_close_should_cancel_active_import(
    compare_tab_widget, tmp_path, monkeypatch, qtbot
):
    started = Event()
    cancellation_observed = Event()
    source = tmp_path / "slow.db"
    source.touch()
    dialog = MagicMock()
    dialog.getOpenFileName.return_value = (str(source), "")
    monkeypatch.setattr(compare_tab, "QFileDialog", dialog)

    class DelayedCompareService:
        def __init__(self, _path):
            pass

        def import_compare_db(self, _path, _name, cancel_requested=None):
            started.set()
            if cancel_requested is None:
                Event().wait(1)
            else:
                while not cancel_requested():
                    Event().wait(0.01)
            cancellation_observed.set()
            raise AssertionError("cancelled import should not return a destination")

    monkeypatch.setattr(
        compare_db_import_worker, "CompareService", DelayedCompareService
    )

    compare_tab_widget._on_import_db()
    worker = compare_tab_widget._import_worker
    assert worker is not None
    assert started.wait(2)

    compare_tab_widget.closeEvent(QCloseEvent())

    assert compare_tab_widget._import_worker is None
    qtbot.waitUntil(
        lambda: (
            worker not in compare_db_import_worker._ACTIVE_COMPARE_DB_IMPORT_WORKERS
        ),
        timeout=5000,
    )
    assert cancellation_observed.is_set()


def test_compare_job_while_running_should_preserve_paths_and_reject_overlap(
    compare_tab_widget, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    calls = []
    started = Event()
    release = Event()

    class DelayedCompareService:
        def run_comparison(self, local_db_path, compare_db_path, cancel_requested=None):
            calls.append((local_db_path, compare_db_path))
            started.set()
            release.wait(5)
            return len(calls)

    model_paths = []
    models = []

    def create_model(path, parent, quality_weights=None):
        model_paths.append(path)
        model = StubCompareTableModel(parent)
        model.quality_weights = dict(quality_weights or {})
        models.append(model)
        return model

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
    assert compare_tab_widget._results_db_path == second_compare_path


def test_report_cancel_should_not_start_worker(
    compare_tab_widget, monkeypatch, tmp_path
):
    compare_tab_widget._results_db_path = tmp_path / "results.duckdb"
    compare_tab_widget._update_report_button_state()
    dialog = MagicMock(return_value=("", "CSV Files (*.csv)"))
    report_worker = MagicMock()
    monkeypatch.setattr(compare_tab, "QFileDialog", MagicMock(getSaveFileName=dialog))
    monkeypatch.setattr(compare_tab, "MediaCompareReportWorker", report_worker)

    compare_tab_widget._on_report_clicked()

    dialog.assert_called_once()
    report_worker.assert_not_called()
    assert compare_tab_widget._report_btn.isEnabled()


def test_report_uses_displayed_results_database_and_ignores_active_filters(
    compare_tab_widget, monkeypatch, tmp_path, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    results_db = tmp_path / "displayed-results.duckdb"
    _create_report_database(results_db)
    model = CompareTableModel(results_db, compare_tab_widget)
    model.set_status_filters(["missing"])
    model.set_search_query("not present in results")
    model.wait_for_page()
    assert model.rowCount() == 0
    compare_tab_widget._model = model
    compare_tab_widget._table_view.setModel(model)
    compare_tab_widget._results_db_path = results_db
    compare_tab_widget._update_report_button_state()
    compare_tab_widget._compare_db_combo.setCurrentIndex(2)

    report_path = tmp_path / "comparison.csv"
    dialog = MagicMock(return_value=(str(report_path), "CSV Files (*.csv)"))
    message_box = MagicMock()
    monkeypatch.setattr(compare_tab, "QFileDialog", MagicMock(getSaveFileName=dialog))
    monkeypatch.setattr(compare_tab, "QMessageBox", message_box)

    compare_tab_widget._on_report_clicked()
    worker = compare_tab_widget._report_worker
    assert worker is not None
    assert worker._compare_db_path == results_db
    assert worker._destination_path == Path(FileUtils.normalize_path(report_path))
    assert not compare_tab_widget._report_btn.isEnabled()
    assert not compare_tab_widget._compare_btn.isEnabled()
    compare_tab_widget._on_report_clicked()
    assert dialog.call_count == 1

    qtbot.waitUntil(lambda: compare_tab_widget._report_worker is None, timeout=5000)

    assert compare_tab_widget._report_btn.isEnabled()
    assert compare_tab_widget._compare_btn.isEnabled()
    assert message_box.information.called
    with report_path.open(encoding="utf-8", newline="") as report_file:
        report_rows = list(csv.reader(report_file))
    report_text = " ".join(" ".join(row) for row in report_rows)
    assert "Missing result" in report_text
    assert "Other local" in report_text
    assert "Other compare" in report_text
    assert "Match local" in report_text
    assert "Match result" in report_text

    dialog_args = dialog.call_args.args
    assert dialog_args[1] == "Save Compare Report"
    assert re.fullmatch(r"mve_compare_\d{12}\.csv", Path(dialog_args[2]).name)
    assert dialog_args[3] == "CSV Files (*.csv)"


def test_report_failure_restores_button_and_allows_retry(
    compare_tab_widget, monkeypatch, tmp_path, qtbot
):
    invalid_db = tmp_path / "invalid.duckdb"
    connection = duckdb.connect(str(invalid_db))
    connection.close()
    valid_db = tmp_path / "valid.duckdb"
    _create_report_database(valid_db)
    failed_path = tmp_path / "failed.csv"
    successful_path = tmp_path / "successful.csv"
    dialog = MagicMock(
        side_effect=[
            (str(failed_path), "CSV Files (*.csv)"),
            (str(successful_path), "CSV Files (*.csv)"),
        ]
    )
    message_box = MagicMock()
    monkeypatch.setattr(compare_tab, "QFileDialog", MagicMock(getSaveFileName=dialog))
    monkeypatch.setattr(compare_tab, "QMessageBox", message_box)
    compare_tab_widget._results_db_path = invalid_db
    compare_tab_widget._update_report_button_state()

    compare_tab_widget._on_report_clicked()
    qtbot.waitUntil(lambda: compare_tab_widget._report_worker is None, timeout=5000)

    assert not failed_path.exists()
    assert compare_tab_widget._report_btn.isEnabled()
    assert message_box.critical.called

    compare_tab_widget._results_db_path = valid_db
    compare_tab_widget._update_report_button_state()
    compare_tab_widget._on_report_clicked()
    qtbot.waitUntil(lambda: compare_tab_widget._report_worker is None, timeout=5000)

    assert successful_path.exists()
    assert compare_tab_widget._report_btn.isEnabled()
    assert message_box.information.called


def test_compare_job_when_tab_closes_should_retain_worker_until_finished(
    compare_tab_widget, monkeypatch, qtbot
):
    started = Event()
    release = Event()

    class DelayedCompareService:
        def run_comparison(self, local_db_path, compare_db_path, cancel_requested=None):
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


def test_compare_tab_close_should_cancel_active_worker(
    compare_tab_widget, monkeypatch, qtbot
):
    started = Event()
    cancellation_observed = Event()

    class DelayedCompareService:
        def run_comparison(self, local_db_path, compare_db_path, cancel_requested):
            started.set()
            while not cancel_requested():
                Event().wait(0.01)
            cancellation_observed.set()
            return 0

    monkeypatch.setattr(compare_worker, "CompareService", DelayedCompareService)
    compare_tab_widget._on_compare()
    worker = compare_tab_widget._worker
    assert worker is not None
    assert started.wait(2)

    compare_tab_widget.closeEvent(QCloseEvent())

    assert compare_tab_widget._worker is None
    qtbot.waitUntil(lambda: worker not in _ACTIVE_COMPARE_WORKERS, timeout=5000)
    assert cancellation_observed.is_set()


def test_compare_job_after_failure_should_restore_controls_and_allow_retry(
    compare_tab_widget, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)
    calls = []

    class RetryCompareService:
        def run_comparison(self, local_db_path, compare_db_path, cancel_requested=None):
            calls.append((local_db_path, compare_db_path))
            if len(calls) == 1:
                raise RuntimeError("comparison failed")
            return 1

    model_paths = []
    models = []

    def create_model(path, parent, quality_weights=None):
        model_paths.append(path)
        model = StubCompareTableModel(parent)
        model.quality_weights = quality_weights
        models.append(model)
        return model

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
    assert models[0].quality_weights == compare_tab_widget._compare_weights

    compare_tab_widget._compare_weight_controls["bitrate"].setValue(25)

    assert models[0].quality_weights["bitrate"] == 25


def test_compare_query_failure_should_show_actionable_error_and_clear_on_recovery(
    compare_tab_widget, monkeypatch, qtbot
):
    qtbot.addWidget(compare_tab_widget)

    class EmptyComparisonService:
        def run_comparison(self, local_db_path, compare_db_path, cancel_requested=None):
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
