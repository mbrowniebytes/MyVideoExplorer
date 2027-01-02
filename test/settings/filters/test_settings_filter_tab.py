from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import duckdb
import pytest
from PySide6.QtCore import QObject, Qt, QTimer, Slot
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox, QPushButton, QSpinBox, QToolButton, QWidget

from MyVideoExplorer.app.filter_save_payload import FilterSavePayload
from MyVideoExplorer.db.filters.db_filters import (
    DbFilters,
    FilterCatalogExportRecord,
    FilterCatalogExportSnapshot,
    FilterExportSnapshotCancelled,
)
from MyVideoExplorer.folder_filter.filter_criteria_dialog import FilterCriteriaDialog
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.filters.export_filter_item import ExportFilterItem
from MyVideoExplorer.settings.filters.export_manual_item import ExportManualItem
from MyVideoExplorer.settings.filters.filter_export_payload import FilterExportPayload
from MyVideoExplorer.settings.filters.filter_import_result import FilterImportResult
from MyVideoExplorer.settings.filters.filter_refresh_worker import FilterRefreshWorker
from MyVideoExplorer.settings.filters.settings_filter_export_snapshot_worker import (
    SettingsFilterExportSnapshotWorker,
)
from MyVideoExplorer.settings.filters.settings_filter_header import SettingsFilterHeader
from MyVideoExplorer.settings.filters.settings_filter_tab import SettingsFilterTab
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton


@pytest.fixture
def state():
    mock_state = MagicMock(spec=SettingsState)
    mock_state.media_configs = []
    mock_state.tags = []
    mock_state.saved_filters = [
        {"name": "Alpha", "filters": [{"filter": "Folder", "value": "abc"}]},
        {"name": "Beta", "filters": [{"filter": "Title", "value": "xyz"}]},
    ]
    return mock_state


@pytest.fixture
def tab(qtbot, state):
    widget = SettingsFilterTab(state, MagicMock(), LangEn())
    qtbot.addWidget(widget)
    widget.resize(700, 500)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def test_filter_toolbar_controls_should_be_slightly_smaller_than_base_font(tab):
    toolbar_font_size = APP_THEME.font_size - 2

    assert tab._search_edit.font().pointSize() == toolbar_font_size
    assert tab._criteria_combo.font().pointSize() == toolbar_font_size
    assert tab._group_combo.font().pointSize() == toolbar_font_size


def _active_dialog(tab: SettingsFilterTab) -> FilterCriteriaDialog:
    dialog = tab._active_dialog
    assert dialog is not None
    QTest.qWait(1)
    if dialog._preview_worker is not None:
        deadline = time.monotonic() + 5
        while dialog._preview_worker is not None:
            assert time.monotonic() < deadline
            QTest.qWait(5)
    return dialog


def _dialog_button(dialog: FilterCriteriaDialog, tooltip: str) -> QToolButton:
    buttons = [
        b for b in dialog.findChildren(QToolButton) if b.toolTip().startswith(tooltip)
    ]
    assert buttons, f"button '{tooltip}' not found"
    return buttons[0]


def test_filter_rows_with_saved_filters_should_have_edit_left_and_delete_right(tab):
    table = tab._filter_table_widget
    assert table is not None
    assert table.rowCount() == 2

    edit_btn = table.cellWidget(0, SettingsFilterTab.COL_EDIT)
    delete_btn = table.cellWidget(0, SettingsFilterTab.COL_DELETE)
    assert isinstance(edit_btn, QToolButton)
    assert isinstance(delete_btn, QToolButton)
    assert "Edit" in edit_btn.toolTip()
    assert "Delete" in delete_btn.toolTip()
    assert SettingsFilterTab.COL_EDIT < SettingsFilterTab.COL_NAME
    assert SettingsFilterTab.COL_DELETE == table.columnCount() - 1
    assert table.wordWrap() is False
    assert table.textElideMode() == Qt.TextElideMode.ElideRight
    assert table.horizontalHeaderItem(SettingsFilterTab.COL_COUNT).text() == "Media"
    assert (
        table.horizontalHeaderItem(SettingsFilterTab.COL_CRITERIA_COUNT).text()
        == "Criteria"
    )
    assert table.horizontalHeaderItem(SettingsFilterTab.COL_TYPES).text() == ""
    header = table.horizontalHeader()
    assert isinstance(header, SettingsFilterHeader)
    assert header.sectionsClickable()
    assert table.columnWidth(SettingsFilterTab.COL_CRITERIA_COUNT) == 40
    assert isinstance(table.cellWidget(0, SettingsFilterTab.COL_REFRESH), QToolButton)


def test_grouped_headers_should_match_regular_header_background(tab):
    table = tab._filter_table_widget
    assert table is not None
    header = table.horizontalHeader()
    image = header.grab().toImage()
    y = 2
    columns = (
        SettingsFilterTab.COL_NAME,
        SettingsFilterTab.COL_GROUP,
        SettingsFilterTab.COL_COUNT,
        SettingsFilterTab.COL_CRITERIA_COUNT,
    )
    colors = [
        image.pixelColor(header.sectionViewportPosition(column) + 2, y)
        for column in columns
    ]

    assert all(color == colors[0] for color in colors)


def test_movie_count_column_should_display_cached_count_and_be_sortable(tab, state):
    state.saved_filters[0]["total_count"] = 12
    state.saved_filters[1]["total_count"] = 4
    tab._refresh_filter_list()

    table = tab._filter_table_widget
    assert table is not None
    assert table.item(0, SettingsFilterTab.COL_COUNT).text() == "12"
    assert table.horizontalHeader().isSortIndicatorShown()
    tab._on_sort_changed(SettingsFilterTab.COL_COUNT, Qt.SortOrder.DescendingOrder)
    assert table.item(0, SettingsFilterTab.COL_NAME).text() == "Alpha"
    assert table.item(1, SettingsFilterTab.COL_NAME).text() == "Beta"
    tab._on_sort_changed(SettingsFilterTab.COL_COUNT, Qt.SortOrder.AscendingOrder)
    assert table.item(0, SettingsFilterTab.COL_NAME).text() == "Beta"


def test_criteria_count_column_should_be_sortable(tab, state):
    state.saved_filters = [
        {"name": "Few", "filters": [{"filter": "title", "value": "one"}]},
        {
            "name": "Many",
            "filters": [
                {"filter": "title", "value": "one"},
                {"filter": "genre", "value": "drama"},
                {"filter": "year", "value": "2000"},
            ],
        },
        {
            "name": "Some",
            "filters": [
                {"filter": "title", "value": "one"},
                {"filter": "genre", "value": "drama"},
            ],
        },
    ]
    tab._refresh_filter_list()

    table = tab._filter_table_widget
    assert table is not None
    tab._on_sort_changed(
        SettingsFilterTab.COL_CRITERIA_COUNT, Qt.SortOrder.AscendingOrder
    )
    assert [
        table.item(row, SettingsFilterTab.COL_NAME).text()
        for row in range(table.rowCount())
    ] == ["Few", "Some", "Many"]
    tab._on_sort_changed(
        SettingsFilterTab.COL_CRITERIA_COUNT, Qt.SortOrder.DescendingOrder
    )
    assert [
        table.item(row, SettingsFilterTab.COL_NAME).text()
        for row in range(table.rowCount())
    ] == ["Many", "Some", "Few"]


def test_criteria_count_column_should_display_two_digit_counts(tab, state):
    state.saved_filters = [
        {
            "name": "Many",
            "filters": [
                {"filter": "title", "value": str(index)} for index in range(99)
            ],
        }
    ]
    tab._refresh_filter_list()

    table = tab._filter_table_widget
    assert table is not None
    assert table.item(0, SettingsFilterTab.COL_CRITERIA_COUNT).text() == "99"
    assert table.columnWidth(SettingsFilterTab.COL_CRITERIA_COUNT) == 40


def test_filter_name_header_click_should_sort_rows(tab, state):
    state.saved_filters = [
        {"name": "Zulu", "filters": []},
        {"name": "Alpha", "filters": []},
    ]
    tab._refresh_filter_list()

    table = tab._filter_table_widget
    assert table is not None
    header = table.horizontalHeader()
    header_rect = header.rect()
    click_point = header.viewport().rect().center()
    click_point.setX(
        header.sectionViewportPosition(SettingsFilterTab.COL_NAME)
        + header.sectionSize(SettingsFilterTab.COL_NAME) // 2
    )
    click_point.setY(header_rect.center().y())

    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=click_point)

    assert tab._sort_column == SettingsFilterTab.COL_NAME
    assert [
        table.item(row, SettingsFilterTab.COL_NAME).text()
        for row in range(table.rowCount())
    ] == sorted(
        ["Zulu", "Alpha"],
        reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
    )


def test_criteria_header_click_should_sort_by_criteria_quantity(tab, state):
    state.saved_filters = [
        {"name": "Few", "filters": [{"filter": "title", "value": "one"}]},
        {
            "name": "Many",
            "filters": [{"filter": "title", "value": str(index)} for index in range(3)],
        },
        {
            "name": "Some",
            "filters": [
                {"filter": "title", "value": "one"},
                {"filter": "genre", "value": "drama"},
            ],
        },
    ]
    tab._refresh_filter_list()

    table = tab._filter_table_widget
    assert table is not None
    header = table.horizontalHeader()
    x = (
        header.sectionViewportPosition(SettingsFilterTab.COL_CRITERIA_COUNT)
        + header.sectionSize(SettingsFilterTab.COL_CRITERIA_COUNT) // 2
    )
    position = header.viewport().rect().center()
    position.setX(x)

    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=position)

    assert tab._sort_column == SettingsFilterTab.COL_CRITERIA_COUNT
    assert header.sortIndicatorSection() == SettingsFilterTab.COL_CRITERIA_COUNT
    assert [
        table.item(row, SettingsFilterTab.COL_NAME).text()
        for row in range(table.rowCount())
    ] == ["Few", "Some", "Many"]


def test_criteria_header_click_on_type_half_should_sort_by_criteria_quantity(
    tab, state
):
    state.saved_filters = [
        {"name": "Few", "filters": [{"filter": "title", "value": "one"}]},
        {
            "name": "Many",
            "filters": [{"filter": "title", "value": str(index)} for index in range(3)],
        },
    ]
    tab._refresh_filter_list()

    table = tab._filter_table_widget
    assert table is not None
    header = table.horizontalHeader()
    position = header.viewport().rect().center()
    position.setX(
        header.sectionViewportPosition(SettingsFilterTab.COL_TYPES)
        + header.sectionSize(SettingsFilterTab.COL_TYPES) // 2
    )

    QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=position)

    assert tab._sort_column == SettingsFilterTab.COL_CRITERIA_COUNT
    assert [
        table.item(row, SettingsFilterTab.COL_NAME).text()
        for row in range(table.rowCount())
    ] == ["Few", "Many"]


def test_movie_count_column_should_reflect_selected_media_folders(qtbot, tmp_path):
    state = MagicMock(spec=SettingsState)
    state.media_configs = [
        {"path": "/media/a"},
        {"path": "/media/b"},
    ]
    state.selected_media_folders = ["/media/a"]
    state.tags = []
    store = DbFilters(
        state,
        tmp_path / "filters.db",
    )
    store.replace_all([{"name": "Selected", "filters": []}])
    with duckdb.connect(store.path_utils.normalize_path(store.db_path)) as con:
        con.execute(
            "UPDATE media_filters SET folder_counts = map(['/media/a', '/media/b'], [3, 7]), "
            "total_count = 10 WHERE name = 'Selected'"
        )
    state.filter_store = store
    state.saved_filters = store.list_filters()

    tab = SettingsFilterTab(state, MagicMock(), LangEn())
    qtbot.addWidget(tab)

    table = tab._filter_table_widget
    assert table is not None
    count_item = table.item(0, SettingsFilterTab.COL_COUNT)
    assert count_item is not None
    assert count_item.text() == "3"


def test_delete_filter_with_more_than_ten_matches_should_require_confirmation(
    qtbot, tab, state, monkeypatch
):
    state.saved_filters[0]["total_count"] = 11
    answers = [QMessageBox.StandardButton.No]
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.QMessageBox.question",
        lambda *args, **kwargs: answers.pop(0),
    )

    tab._request_delete("Alpha")
    assert not state.delete_filter.called

    answers.append(QMessageBox.StandardButton.Yes)
    tab._request_delete("Alpha")
    qtbot.waitUntil(lambda: state.delete_filter.called)
    state.delete_filter.assert_called_once_with("Alpha")


def test_row_refresh_button_should_update_movie_count_off_gui_thread(qtbot, tmp_path):
    media_db = tmp_path / "media.db"
    from MyVideoExplorer.db.db_migrations import DbMigrations

    DbMigrations(str(media_db)).run_migrations()
    with duckdb.connect(media_db.as_posix()) as con:
        con.execute(
            "INSERT INTO media_file (id, media_path, file_path, type, title) VALUES "
            "(1, '/media', '/media/Movie/movie.mkv', 'video', 'Movie')"
        )

    state = MagicMock(spec=SettingsState)
    state.media_configs = [{"path": "/media"}]
    state.selected_media_folders = []
    state.tags = []
    state.get_db_path.side_effect = lambda _config: media_db.as_posix()
    store = DbFilters(
        state,
        tmp_path / "filters.db",
    )
    store.replace_all([{"name": "All Movies", "filters": []}])
    state.filter_store = store
    state.saved_filters = store.list_filters()
    state.load_filters.side_effect = lambda: setattr(
        state, "saved_filters", store.list_filters()
    )

    tab = SettingsFilterTab(state, MagicMock(), LangEn())
    qtbot.addWidget(tab)
    table = tab._filter_table_widget
    assert table is not None
    refresh_button = table.cellWidget(0, SettingsFilterTab.COL_REFRESH)
    assert isinstance(refresh_button, QToolButton)
    qtbot.mouseClick(refresh_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: tab._active_refresh_worker is None)

    refreshed = store.get_filter("All Movies")
    assert refreshed is not None
    assert refreshed["total_count"] == 1
    count_item = table.item(0, SettingsFilterTab.COL_COUNT)
    assert count_item is not None
    assert count_item.text() == "1"


def test_filter_refresh_worker_should_continue_after_failed_filter_and_cancel_between_items():
    store = MagicMock(spec=DbFilters)
    store.refresh_filter.side_effect = [RuntimeError("broken"), {"name": "Beta"}]
    worker = FilterRefreshWorker(store, ["Alpha", "Beta"])
    failed = []
    updated = []
    worker.failed.connect(lambda name, error: failed.append((name, error)))
    worker.updated.connect(lambda name: updated.append(name))

    worker.run()

    assert [call.args[0] for call in store.refresh_filter.call_args_list] == [
        "Alpha",
        "Beta",
    ]
    assert failed == [("Alpha", "broken")]
    assert updated == ["Beta"]


def test_filter_refresh_worker_should_cancel_before_next_filter():
    store = MagicMock(spec=DbFilters)
    worker = FilterRefreshWorker(store, ["Alpha", "Beta"])
    interruption_checks = iter([False, True])
    worker.isInterruptionRequested = MagicMock(
        side_effect=lambda: next(interruption_checks)
    )

    worker.run()

    store.refresh_filter.assert_called_once()
    assert store.refresh_filter.call_args.args == ("Alpha",)
    assert isinstance(
        store.refresh_filter.call_args.kwargs["cancellation"],
        type(worker.cancellation),
    )


def test_refresh_requested_during_active_worker_should_run_afterward(
    qtbot, tab, state, monkeypatch
):
    state.filter_store = MagicMock(spec=DbFilters)
    workers = []

    def create_worker(_store, names):
        worker = MagicMock()
        worker.names = list(names)
        workers.append(worker)
        return worker

    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.FilterRefreshWorker",
        create_worker,
    )
    tab._start_filter_refresh(["Alpha"], is_bulk=False)
    tab._start_filter_refresh(["Beta"], is_bulk=False)

    assert getattr(tab, "_pending_refreshes", []) == [(["Beta"], False)]

    tab._on_filter_refresh_finished()
    qtbot.waitUntil(lambda: len(workers) == 2)

    assert workers[0].names == ["Alpha"]
    assert workers[1].names == ["Beta"]


def test_bulk_filter_refresh_should_notify_count_consumers(tab, state, monkeypatch):
    state.filter_store = MagicMock(spec=DbFilters)
    state.filter_counts_changed = MagicMock()
    worker = MagicMock()
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.FilterRefreshWorker",
        lambda *_args: worker,
    )
    tab._start_filter_refresh(["Alpha", "Beta"], is_bulk=True)
    tab._on_filter_refreshed("Alpha")
    state.filter_counts_changed.emit.reset_mock()

    tab._on_filter_refresh_finished()

    state.load_filters.assert_called_once_with()
    state.filter_counts_changed.emit.assert_called_once_with()


def test_filter_save_during_refresh_should_queue_latest_criteria_refresh(
    qtbot, tab, state, monkeypatch
):
    state.filter_store = MagicMock(spec=DbFilters)
    workers = []

    def create_worker(_store, names):
        worker = MagicMock()
        worker.names = list(names)
        workers.append(worker)
        return worker

    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.FilterRefreshWorker",
        create_worker,
    )
    tab._start_filter_refresh(["Alpha"], is_bulk=False)
    tab._persist_save(
        "Alpha",
        FilterSavePayload(
            name="Alpha",
            filters=[{"filter": "Title", "value": "latest"}],
            sort_option="default",
            manual_items=[],
            group_id=None,
            is_visible=True,
        ),
    )

    state.save_filter.assert_called_once_with(
        "Alpha",
        [{"filter": "Title", "value": "latest"}],
        original_name="Alpha",
        sort_option="default",
        manual_items=None,
        group_id=None,
        is_visible=True,
    )
    assert tab._pending_refreshes == [(["Alpha"], False)]

    tab._on_filter_refreshed("Alpha")
    tab._on_filter_refresh_finished()
    qtbot.waitUntil(lambda: len(workers) == 2)

    assert workers[1].names == ["Alpha"]


def test_filter_import_should_report_partial_application_failures(
    qtbot, tab, state, monkeypatch
):
    state.filter_store = MagicMock(spec=DbFilters)
    state.filter_store.list_groups.return_value = []
    state.filter_store.list_filters.return_value = []
    state.filter_store.resolve_manual_items.side_effect = lambda items: items
    state.filter_store.save_filter.side_effect = [
        None,
        ValueError("Invalid filter criteria"),
        RuntimeError("Catalog write failed"),
    ]
    payload = FilterExportPayload(
        app_version="1.0",
        groups=[],
        filters=[
            ExportFilterItem(name=name, filters=[], sort_option="default")
            for name in ("Imported", "Invalid", "Unavailable")
        ],
    )
    messages = []
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.QMessageBox.warning",
        lambda *_args: messages.append(_args[-1]),
    )

    tab._on_import_data_ready(payload)
    tab._on_import_finished()
    qtbot.waitUntil(lambda: len(messages) == 1, timeout=1000)

    assert state.filter_store.save_filter.call_count == 3
    assert state.publish_filter_import_result.call_count == 1
    assert state.batch_filter_updates.call_count == 0
    assert len(messages) == 1
    assert "1 filter imported" in messages[0]
    assert "Invalid filter criteria" in messages[0]
    assert "Catalog write failed" in messages[0]


def test_filter_import_persistence_keeps_the_gui_responsive(qtbot, tab, monkeypatch):
    main_thread = threading.get_ident()
    started = threading.Event()
    finished = threading.Event()
    write_threads: list[int] = []

    class _Store:
        @staticmethod
        def list_groups():
            return []

        def save_filter(self, *_args, **_kwargs):
            write_threads.append(threading.get_ident())
            started.set()
            time.sleep(0.15)
            finished.set()

        @staticmethod
        def list_filters():
            return [{"name": "Slow Filter"}]

    class _StateReceiver(QObject):
        def __init__(self):
            super().__init__()
            self.filter_store = _Store()
            self.published_thread: int | None = None
            self.saved_filters = []

        @Slot(object)
        def publish_filter_import_result(self, result):
            self.published_thread = threading.get_ident()
            self.saved_filters = list(result.saved_filters)

    receiver = _StateReceiver()
    tab.state = receiver
    messages = []
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.QMessageBox.information",
        lambda *_args: messages.append(_args),
    )
    tab._set_export_import_enabled(False)
    heartbeat: list[bool] = []
    timer = QTimer(tab)
    timer.timeout.connect(lambda: heartbeat.append(True))
    timer.start(5)
    payload = FilterExportPayload(
        app_version="1.0",
        groups=[],
        filters=[
            ExportFilterItem(name="Slow Filter", filters=[], sort_option="default")
        ],
    )

    tab._on_import_data_ready(payload)
    tab._on_import_finished()

    assert started.wait(timeout=1)
    assert not finished.is_set()
    assert not tab._import_btn.isEnabled()
    assert not tab._filter_table_widget.isEnabled()
    qtbot.waitUntil(finished.is_set, timeout=1000)
    qtbot.waitUntil(lambda: tab._import_btn.isEnabled(), timeout=1000)

    assert heartbeat
    assert write_threads and write_threads[0] != main_thread
    assert receiver.published_thread == main_thread
    assert receiver.saved_filters == [{"name": "Slow Filter"}]


def test_filter_import_cancel_message_describes_partial_persistence(
    qtbot, tab, monkeypatch
):
    messages = []
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.QMessageBox.warning",
        lambda *_args: messages.append(_args),
    )
    tab._import_result = FilterImportResult(
        imported_filters=1,
        failures=(),
        saved_filters=(),
        cancelled=True,
    )
    tab._import_parse_finished = True
    tab._import_persistence_finished = True

    tab._finish_import_if_ready()

    assert len(messages) == 1
    assert "1 filter was saved" in messages[0][2]
    assert "Saved changes remain in the catalog" in messages[0][2]


def test_filter_export_snapshot_runs_off_thread_and_preserves_manual_order(
    qtbot, tab, monkeypatch, tmp_path
):
    main_thread = threading.get_ident()
    started = threading.Event()
    finished = threading.Event()
    worker_threads: list[int] = []
    report_path = tmp_path / "filters.json"

    snapshot = FilterCatalogExportSnapshot(
        filters=(
            FilterCatalogExportRecord(
                name="Manual",
                criteria_json='[{"filter":"title","value":"group"}]',
                sort_option="manual",
                group_name="Playlists",
                is_system=False,
                is_visible=True,
                manual_items=(
                    ("/media/a", "Group/Beta.mp4"),
                    ("/media/a", "Group/Alpha.mp4"),
                ),
            ),
            FilterCatalogExportRecord(
                name="System",
                criteria_json="[]",
                sort_option="default",
                group_name=None,
                is_system=True,
                is_visible=True,
                manual_items=(),
            ),
        ),
        groups=(
            (1004, "Edited Recently", True),
            (42, "Playlists", False),
        ),
    )

    class _Store:
        def get_export_snapshot(self, _cancel_requested):
            worker_threads.append(threading.get_ident())
            started.set()
            time.sleep(0.15)
            finished.set()
            return snapshot

    tab.state = SimpleNamespace(filter_store=_Store())
    messages = []
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.QFileDialog.getSaveFileName",
        lambda *_args: (str(report_path), ""),
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_tab.QMessageBox.information",
        lambda *_args: messages.append(_args),
    )
    heartbeat: list[bool] = []
    timer = QTimer(tab)
    timer.timeout.connect(lambda: heartbeat.append(True))
    timer.start(5)

    tab._on_export_clicked()

    assert started.wait(timeout=1)
    assert not finished.is_set()
    assert not tab._export_btn.isEnabled()
    assert not tab._filter_table_widget.isEnabled()
    qtbot.waitUntil(lambda: report_path.is_file(), timeout=1000)
    qtbot.waitUntil(lambda: len(messages) == 1, timeout=1000)
    data = json.loads(report_path.read_text(encoding="utf-8"))

    assert heartbeat
    assert worker_threads and worker_threads[0] != main_thread
    assert data["groups"] == [{"group_id": 42, "name": "Playlists"}]
    assert [item["name"] for item in data["filters"]] == ["Manual"]
    assert [item["order_index"] for item in data["filters"][0]["manual_items"]] == [
        1,
        2,
    ]
    assert [item["rel_path"] for item in data["filters"][0]["manual_items"]] == [
        "Group/Beta.mp4",
        "Group/Alpha.mp4",
    ]


def test_filter_export_snapshot_worker_stops_at_a_cancellation_checkpoint(qtbot):
    started = threading.Event()
    release = threading.Event()

    class _Store:
        def get_export_snapshot(self, cancel_requested):
            started.set()
            release.wait(timeout=2)
            if cancel_requested():
                raise FilterExportSnapshotCancelled
            return FilterCatalogExportSnapshot(filters=(), groups=())

    worker = SettingsFilterExportSnapshotWorker(cast(DbFilters, _Store()))
    with qtbot.waitSignal(worker.cancelled, timeout=1000):
        worker.start()
        assert started.wait(timeout=1)
        worker.requestInterruption()
        release.set()

    assert worker.payload is None


def test_add_filter_button_should_share_row_with_search_controls(tab):
    search_edit = tab._search_edit
    assert search_edit is not None
    refresh_button = tab._refresh_all_btn
    assert refresh_button is not None
    assert refresh_button.toolTip() == "Refresh all saved filters"
    add_buttons = [
        b for b in tab.findChildren(QToolButton) if b.toolTip() == "Add New Filter"
    ]
    assert len(add_buttons) == 1
    add_center = add_buttons[0].mapTo(tab, add_buttons[0].rect().center())
    search_center = search_edit.mapTo(tab, search_edit.rect().center())
    assert abs(add_center.y() - search_center.y()) <= search_edit.height()
    refresh_center = refresh_button.mapTo(tab, refresh_button.rect().center())
    assert refresh_center.x() < add_center.x()
    progress_bar = tab._bulk_progress_bar
    assert progress_bar is not None
    assert progress_bar.parentWidget() is refresh_button.parentWidget()
    add_x_before = add_buttons[0].mapTo(tab, add_buttons[0].rect().topLeft()).x()
    progress_bar.show()
    button_pos = refresh_button.mapTo(tab, refresh_button.rect().topLeft())
    progress_pos = progress_bar.mapTo(tab, progress_bar.rect().topLeft())
    assert progress_pos.x() == button_pos.x()
    assert (
        progress_pos.y() + progress_bar.height()
        == button_pos.y() + refresh_button.height()
    )
    assert (
        add_buttons[0].mapTo(tab, add_buttons[0].rect().topLeft()).x() == add_x_before
    )


def test_edit_button_click_should_open_non_blocking_dialog(qtbot, tab):
    table = tab._filter_table_widget
    assert table is not None
    edit_btn = table.cellWidget(1, SettingsFilterTab.COL_EDIT)
    assert isinstance(edit_btn, QToolButton)

    qtbot.mouseClick(edit_btn, Qt.MouseButton.LeftButton)

    dialog = _active_dialog(tab)
    assert dialog.isVisible()
    assert dialog.original_name == "Beta"
    assert dialog.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.reject()


def test_dialog_save_after_rename_should_persist_with_original_name(qtbot, tab, state):
    table = tab._filter_table_widget
    assert table is not None
    table.selectRow(0)
    tab._on_double_click(table.model().index(0, SettingsFilterTab.COL_NAME))
    dialog = _active_dialog(tab)
    assert dialog._name_edit is not None
    dialog._name_edit.setText("Alpha Renamed")

    qtbot.mouseClick(_dialog_button(dialog, "Save"), Qt.MouseButton.LeftButton)

    # Persistence is deferred until after the dialog has closed
    assert not dialog.isVisible()
    qtbot.waitUntil(lambda: state.save_filter.called)
    call_kwargs = state.save_filter.call_args[1]
    assert state.save_filter.call_args[0][0] == "Alpha Renamed"
    assert state.save_filter.call_args[0][1] == [{"filter": "Folder", "value": "abc"}]
    assert call_kwargs["original_name"] == "Alpha"
    assert call_kwargs["sort_option"] == "default"
    assert call_kwargs["manual_items"] is None
    assert call_kwargs["is_visible"] is True


def test_row_delete_button_should_delete_filter(qtbot, tab, state):
    table = tab._filter_table_widget
    assert table is not None
    delete_btn = table.cellWidget(0, SettingsFilterTab.COL_DELETE)
    assert isinstance(delete_btn, QToolButton)

    assert isinstance(delete_btn, DelayedDeleteButton)
    delete_btn._unlock()
    qtbot.mouseClick(delete_btn, Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: state.delete_filter.called)
    state.delete_filter.assert_called_once_with("Alpha")


def test_dialog_delete_after_rename_should_delete_original_name(qtbot, tab, state):
    tab.open_edit_dialog(state.saved_filters[1])
    dialog = _active_dialog(tab)
    assert dialog._name_edit is not None
    dialog._name_edit.setText("Typed")

    delete_btn = _dialog_button(dialog, "Delete Filter")
    assert isinstance(delete_btn, DelayedDeleteButton)
    delete_btn._unlock()
    qtbot.mouseClick(delete_btn, Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: state.delete_filter.called)
    state.delete_filter.assert_called_once_with("Beta")


def test_add_mode_save_should_create_new_filter_with_added_criteria(qtbot, tab, state):
    tab.open_add_filter()
    dialog = _active_dialog(tab)
    combo = dialog._criteria_type_combo
    table = dialog._filter_table
    assert combo is not None
    assert table is not None
    assert dialog._name_edit is not None

    combo.setCurrentText("    Folder")
    qtbot.mouseClick(_dialog_button(dialog, "Add Criteria"), Qt.MouseButton.LeftButton)
    # The new value cell editor is open; type without committing it
    editor = table.indexWidget(table.currentIndex())
    assert editor is not None
    qtbot.keyClicks(editor, "movies")
    dialog._name_edit.setText("New One")

    qtbot.mouseClick(_dialog_button(dialog, "Save"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: state.save_filter.called)
    call_kwargs = state.save_filter.call_args[1]
    assert state.save_filter.call_args[0][0] == "New One"
    assert state.save_filter.call_args[0][1] == [
        {"filter": "Folder", "value": "movies"}
    ]
    assert call_kwargs["original_name"] is None
    assert call_kwargs["sort_option"] == "default"
    assert call_kwargs["manual_items"] is None
    assert call_kwargs["is_visible"] is True


def test_manual_sort_editor_displays_video_order_controls(qtbot, tab, state):
    results = [
        {
            "media_folder": "/media",
            "media_id": 1,
            "rel_path": "A/one.mp4",
            "file_path": "/media/A/one.mp4",
            "title": "One",
            "status": "exists",
        },
        {
            "media_folder": "/media",
            "media_id": 2,
            "rel_path": "B/two.mp4",
            "file_path": "/media/B/two.mp4",
            "title": "Two",
            "status": "exists",
        },
    ]
    state.filter_store = SimpleNamespace(
        list_groups=list,
        db_filter=SimpleNamespace(
            matching_videos=lambda _filters, sort_option, cancellation=None: list(
                results
            )
        ),
    )
    tab.open_add_filter()
    dialog = _active_dialog(tab)
    tree = dialog._results_tree
    sort_combo = dialog._sort_combo
    assert tree is not None
    assert sort_combo is not None
    assert tree.topLevelItemCount() == 2
    assert tree.isColumnHidden(1)

    first_group = tree.topLevelItem(0)
    assert first_group is not None
    first_video = first_group.child(0)
    assert first_video is not None
    assert tree.itemWidget(first_video, 1) is None

    sort_combo.setCurrentIndex(sort_combo.findData("manual"))
    qtbot.waitUntil(lambda: dialog._preview_worker is None)
    assert not tree.isColumnHidden(1)
    first_group = tree.topLevelItem(0)
    assert first_group is not None
    first_video = first_group.child(0)
    assert first_video is not None
    controls = tree.itemWidget(first_video, 1)
    assert isinstance(controls, QWidget)
    first_position = controls.findChild(QSpinBox)
    assert isinstance(first_position, QSpinBox)
    assert first_position.isEnabled()
    buttons = controls.findChildren(QPushButton)
    assert [button.toolTip() for button in buttons] == ["Move up", "Move down"]
    first_position.setValue(2)
    assert [item["media_id"] for item in dialog._result_items] == [2, 1]
    reordered_positions = []
    for index in range(tree.topLevelItemCount()):
        group = tree.topLevelItem(index)
        assert group is not None
        video = group.child(0)
        assert video is not None
        row_controls = tree.itemWidget(video, 1)
        assert isinstance(row_controls, QWidget)
        position = row_controls.findChild(QSpinBox)
        assert isinstance(position, QSpinBox)
        reordered_positions.append(position.value())
    assert reordered_positions == [1, 2]

    saved = []
    assert dialog._name_edit is not None
    dialog._name_edit.setText("Manual test")
    dialog.saved.connect(lambda payload: saved.append(payload.data))
    dialog._on_save()
    assert [item["media_id"] for item in saved[0].manual_items] == [2, 1]


def test_import_should_honor_manual_order_and_clear_group(qtbot, tab, state):
    state.filter_store = MagicMock()
    state.filter_store.list_groups.return_value = []
    state.filter_store.resolve_manual_items.side_effect = lambda items: items
    payload = FilterExportPayload(
        app_version="1.0",
        groups=[],
        filters=[
            ExportFilterItem(
                name="Imported",
                filters=[],
                sort_option="manual",
                manual_items=[
                    ExportManualItem(
                        order_index=2, media_folder="/library", rel_path="two.mkv"
                    ),
                    ExportManualItem(
                        order_index=1, media_folder="/library", rel_path="one.mkv"
                    ),
                ],
            )
        ],
    )

    tab._on_import_data_ready(payload)
    qtbot.waitUntil(lambda: state.filter_store.save_filter.called, timeout=1000)

    resolved_items = state.filter_store.resolve_manual_items.call_args.args[0]
    assert [item["rel_path"] for item in resolved_items] == ["one.mkv", "two.mkv"]
    call_kwargs = state.filter_store.save_filter.call_args.kwargs
    assert call_kwargs["group_id"] is None
    assert [item["rel_path"] for item in call_kwargs["manual_items"]] == [
        "one.mkv",
        "two.mkv",
    ]


def test_rebuild_needed_manual_filter_should_show_warning_icon(tab, state):
    state.saved_filters = [
        {
            "name": "Needs Rebuild",
            "filters": [],
            "sort_option": "manual",
            "needs_rebuild": True,
        }
    ]
    tab._refresh_filter_list()

    table = tab._filter_table_widget
    assert table is not None
    name_item = table.item(0, SettingsFilterTab.COL_NAME)
    assert name_item is not None
    assert "needs refresh" in name_item.toolTip().casefold()
    assert not name_item.icon().isNull()


def test_save_with_empty_name_should_keep_dialog_open(qtbot, tab, state):
    tab.open_add_filter()
    dialog = _active_dialog(tab)

    qtbot.mouseClick(_dialog_button(dialog, "Save"), Qt.MouseButton.LeftButton)

    assert dialog.isVisible()
    assert not state.save_filter.called
    dialog.reject()


def test_readonly_dialog_should_hide_add_criteria_and_action_buttons(qtbot):
    dialog = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        filter_name="RO",
        filters=[{"filter": "Folder", "value": "abc"}],
        edit_mode=False,
        readonly=True,
        lang=LangEn(),
    )
    qtbot.addWidget(dialog)

    tooltips = {b.toolTip() for b in dialog.findChildren(QToolButton)}
    assert dialog._criteria_type_combo is None
    assert "Add Criteria" not in tooltips
    assert "Save" not in tooltips
    assert "Delete Filter" not in tooltips


def test_system_filter_edit_flow_should_open_with_editable_settings(tab, state):
    state.saved_filters = [
        {
            "name": "System",
            "filters": [{"filter": "Folder", "value": "abc"}],
            "sort_option": "a_z",
            "is_system": True,
            "is_visible": True,
        }
    ]

    tab.open_edit_dialog(state.saved_filters[0])
    dialog = _active_dialog(tab)

    assert not dialog._readonly
    assert dialog._sort_combo is not None and dialog._sort_combo.isEnabled()
    assert dialog._visible_checkbox is not None and dialog._visible_checkbox.isEnabled()
    assert dialog._filter_table is not None and dialog._filter_table.readonly
    assert _dialog_button(dialog, "Save").isEnabled()
    assert _dialog_button(dialog, "Cancel").isEnabled()
    dialog.reject()


def test_system_filter_should_allow_sort_visibility_and_save_without_editing_criteria(
    qtbot,
):
    dialog = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        filter_name="System",
        filters=[{"filter": "Folder", "value": "abc"}],
        sort_option="a_z",
        edit_mode=True,
        is_system=True,
        lang=LangEn(),
    )
    qtbot.addWidget(dialog)
    saved_results = []
    dialog.saved.connect(lambda payload: saved_results.append(payload.data))

    tooltips = {button.toolTip() for button in dialog.findChildren(QToolButton)}
    assert dialog._sort_combo is not None
    assert dialog._visible_checkbox is not None
    assert dialog._filter_table is not None
    assert dialog._sort_combo.isEnabled()
    assert dialog._visible_checkbox.isEnabled()
    assert dialog._filter_table.readonly
    assert dialog._criteria_type_combo is None
    assert "Save" in tooltips
    assert "Cancel" in tooltips
    assert "Delete Filter" not in tooltips

    dialog._sort_combo.setCurrentIndex(dialog._sort_combo.findData("qty_played"))
    dialog._visible_checkbox.setChecked(False)
    dialog._on_save()

    assert saved_results[0].name == "System"
    assert saved_results[0].filters == [{"filter": "Folder", "value": "abc"}]
    assert saved_results[0].sort_option == "qty_played"
    assert saved_results[0].is_visible is False


def test_copy_should_create_filter_from_latest_manual_preview(qtbot, tab, state):
    old_item = {
        "media_folder": "/media",
        "media_id": 1,
        "rel_path": "Film/old.mkv",
        "file_path": "/media/Film/old.mkv",
        "title": "Old",
        "status": "exists",
    }
    new_item = {
        "media_folder": "/media",
        "media_id": 2,
        "rel_path": "Film/new.mkv",
        "file_path": "/media/Film/new.mkv",
        "title": "New",
        "status": "exists",
    }

    def matching_videos(filters, sort_option, cancellation=None):
        assert sort_option == "default"
        value = filters[0]["value"]
        return [old_item if value == "old" else new_item]

    state.filter_store = SimpleNamespace(
        list_groups=lambda: [{"name": "Favorites", "group_id": 17}],
        get_manual_items=lambda _name: [old_item],
        db_filter=SimpleNamespace(matching_videos=matching_videos),
    )
    state.saved_filters = [
        {
            "name": "Original",
            "filters": [{"filter": "Title", "value": "old"}],
            "sort_option": "manual",
            "group_id": 17,
            "is_visible": True,
        }
    ]
    tab.open_edit_dialog(state.saved_filters[0])
    dialog = _active_dialog(tab)
    assert dialog._filter_table is not None
    dialog._filter_table.setRowCount(0)
    dialog._filter_table.add_filter("Title", "new")
    dialog._filter_table._check_empty_state()

    qtbot.mouseClick(_dialog_button(dialog, "Copy filter"), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: dialog._preview_worker is None)
    qtbot.mouseClick(_dialog_button(dialog, "Copy filter"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(lambda: state.save_filter.called)
    assert state.save_filter.call_args.args[0] == "Original - Copy"
    assert state.save_filter.call_args.args[1] == [{"filter": "Title", "value": "new"}]
    assert state.save_filter.call_args.kwargs["original_name"] is None
    assert state.save_filter.call_args.kwargs["group_id"] == 17
    assert [
        item["media_id"] for item in state.save_filter.call_args.kwargs["manual_items"]
    ] == [2]
    assert state.saved_filters[0]["name"] == "Original"


def test_failed_filter_save_should_restore_editor_for_retry(
    qtbot, monkeypatch, tab, state
):
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: None)
    state.filter_store = SimpleNamespace(list_groups=list)
    state.save_filter.side_effect = ValueError("A filter with this name already exists")
    original = state.saved_filters[0]
    tab.open_edit_dialog(original)
    dialog = _active_dialog(tab)
    assert dialog._name_edit is not None
    dialog._name_edit.setText("Alpha Renamed")
    assert dialog._filter_table is not None
    dialog._filter_table.setRowCount(0)
    dialog._filter_table.add_filter("Title", "pending edit")
    dialog._filter_table._check_empty_state()

    qtbot.mouseClick(_dialog_button(dialog, "Save"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: tab._active_dialog is not None and tab._active_dialog is not dialog
    )
    restored = _active_dialog(tab)
    assert restored.original_name == "Alpha"
    assert restored._name_edit is not None
    assert restored._name_edit.text() == "Alpha Renamed"
    assert state.saved_filters[0] is original

    state.save_filter.side_effect = None
    qtbot.mouseClick(_dialog_button(restored, "Save"), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: state.save_filter.call_count == 2)
    assert state.save_filter.call_args.kwargs["original_name"] == "Alpha"
    assert state.save_filter.call_args.args[1] == [
        {"filter": "Title", "value": "pending edit"}
    ]


def test_failed_copy_creation_should_restore_new_filter_for_retry(
    qtbot, monkeypatch, tab, state
):
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: None)
    state.filter_store = SimpleNamespace(
        list_groups=list,
        get_manual_items=lambda _name: [],
    )
    state.save_filter.side_effect = ValueError("A filter with this name already exists")
    original = state.saved_filters[0]
    tab.open_edit_dialog(original)
    dialog = _active_dialog(tab)

    qtbot.mouseClick(_dialog_button(dialog, "Copy filter"), Qt.MouseButton.LeftButton)

    qtbot.waitUntil(
        lambda: tab._active_dialog is not None and tab._active_dialog is not dialog
    )
    restored = _active_dialog(tab)
    assert restored.original_name == "Alpha - Copy"
    assert restored._name_edit is not None
    assert restored._name_edit.text() == "Alpha - Copy"
    assert state.save_filter.call_args.kwargs["original_name"] is None
    assert state.saved_filters[0] is original

    state.save_filter.side_effect = None
    qtbot.mouseClick(_dialog_button(restored, "Save"), Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: state.save_filter.call_count == 2)
    assert state.save_filter.call_args.kwargs["original_name"] is None
    assert state.saved_filters[0] is original


def test_invalid_filter_name_should_keep_editor_open(qtbot, monkeypatch, tab, state):
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: None)
    state.filter_store = SimpleNamespace(list_groups=list)
    tab.open_add_filter()
    dialog = _active_dialog(tab)
    assert dialog._name_edit is not None
    dialog._name_edit.setText("invalid/name")

    qtbot.mouseClick(_dialog_button(dialog, "Save"), Qt.MouseButton.LeftButton)

    assert tab._active_dialog is dialog
    state.save_filter.assert_not_called()


def test_unavailable_preview_should_block_manual_save_and_allow_retry(qtbot):
    item = {
        "media_folder": "/media",
        "media_id": 7,
        "rel_path": "Film/existing.mkv",
        "file_path": "/media/Film/existing.mkv",
        "title": "Existing",
        "status": "exists",
    }
    new_item = {
        "media_folder": "/library/one",
        "media_id": 8,
        "rel_path": "Film/new.mkv",
        "file_path": "/library/one/Film/new.mkv",
        "title": "New",
        "status": "exists",
    }

    def matching_videos(filters, sort_option, cancellation=None):
        if filters and filters[0]["value"] == "after":
            if not preview_restored[0]:
                raise FileNotFoundError("/library/two/media.duckdb is unavailable")
            return [item, new_item]
        return [item]

    preview_restored = [False]
    db_filter = SimpleNamespace(matching_videos=matching_videos)
    dialog = FilterCriteriaDialog(
        genres=[],
        media_configs=[
            {"path": "/library/one"},
            {"path": "/library/two"},
        ],
        state=SimpleNamespace(
            filter_store=SimpleNamespace(list_groups=list, db_filter=db_filter)
        ),
        filters=[{"filter": "Title", "value": "before"}],
        sort_option="manual",
        manual_items=[item],
        edit_mode=False,
        lang=LangEn(),
    )
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog._preview_worker is None)
    assert dialog._name_edit is not None
    dialog._name_edit.setText("Manual filter")
    saved = []
    dialog.saved.connect(lambda payload: saved.append(payload.data))
    assert dialog._filter_table is not None
    dialog._filter_table.setRowCount(0)
    dialog._filter_table.add_filter("Title", "after")
    dialog._filter_table._check_empty_state()
    dialog._refresh_results()
    qtbot.waitUntil(lambda: dialog._preview_worker is None)

    assert dialog._results_complete is False
    assert dialog._results_error_label is not None
    assert (
        "/library/two/media.duckdb is unavailable" in dialog._results_error_label.text()
    )
    assert [result["media_id"] for result in dialog._result_items] == [7]
    dialog._on_save()
    assert dialog.result() == 0
    assert saved == []

    preview_restored[0] = True
    dialog._refresh_results()
    qtbot.waitUntil(lambda: dialog._preview_worker is None)
    assert dialog._results_complete is True
    dialog._on_save()
    assert len(saved) == 1
    assert saved[0].filters == [{"filter": "Title", "value": "after"}]
    assert [result["media_id"] for result in saved[0].manual_items] == [7, 8]


def test_manual_order_capture_should_flatten_nested_drop_shapes(qtbot, tab, state):
    items = [
        {
            "media_folder": "/media",
            "media_id": media_id,
            "rel_path": f"Film/{title}.mkv",
            "file_path": f"/media/Film/{title}.mkv",
            "title": title,
            "status": "exists",
        }
        for media_id, title in ((1, "First"), (2, "Second"))
    ]
    state.filter_store = SimpleNamespace(
        list_groups=list,
        db_filter=SimpleNamespace(
            matching_videos=lambda _filters, sort_option, cancellation=None: items
        ),
    )
    tab.open_add_filter()
    dialog = _active_dialog(tab)
    assert dialog._sort_combo is not None
    dialog._sort_combo.setCurrentIndex(dialog._sort_combo.findData("manual"))
    qtbot.waitUntil(lambda: dialog._preview_worker is None)
    tree = dialog._results_tree
    assert tree is not None
    folder = tree.topLevelItem(0)
    assert folder is not None and folder.childCount() == 2
    first = folder.takeChild(0)
    second = folder.child(0)
    assert first is not None and second is not None
    second.addChild(first)

    dialog._capture_results_order()

    assert [item["media_id"] for item in dialog._result_items] == [2, 1]
    saved = []
    assert dialog._name_edit is not None
    dialog._name_edit.setText("Manual order")
    dialog.saved.connect(lambda payload: saved.append(payload.data))
    dialog._on_save()
    assert [item["media_id"] for item in saved[0].manual_items] == [2, 1]


def test_manual_order_capture_should_preserve_cross_folder_and_repeated_groups(
    qtbot, tab, state
):
    items = [
        {
            "media_folder": "/media",
            "media_id": media_id,
            "rel_path": f"{folder}/{title}.mkv",
            "file_path": f"/media/{folder}/{title}.mkv",
            "title": title,
            "status": "exists",
        }
        for media_id, folder, title in (
            (1, "A", "First"),
            (2, "B", "Second"),
            (3, "A", "Third"),
        )
    ]
    state.filter_store = SimpleNamespace(
        list_groups=list,
        db_filter=SimpleNamespace(
            matching_videos=lambda _filters, sort_option, cancellation=None: items
        ),
    )
    tab.open_add_filter()
    dialog = _active_dialog(tab)
    assert dialog._sort_combo is not None
    dialog._sort_combo.setCurrentIndex(dialog._sort_combo.findData("manual"))
    qtbot.waitUntil(lambda: dialog._preview_worker is None)
    tree = dialog._results_tree
    assert tree is not None and tree.topLevelItemCount() == 3
    first_group = tree.topLevelItem(0)
    second_group = tree.topLevelItem(1)
    assert first_group is not None and second_group is not None
    moved_video = second_group.takeChild(0)
    assert moved_video is not None
    first_group.addChild(moved_video)

    dialog._capture_results_order()

    assert [item["media_id"] for item in dialog._result_items] == [1, 2, 3]
    assert tree.topLevelItemCount() == 3
    saved = []
    assert dialog._name_edit is not None
    dialog._name_edit.setText("Interleaved folders")
    dialog.saved.connect(lambda payload: saved.append(payload.data))
    dialog._on_save()
    assert [item["media_id"] for item in saved[0].manual_items] == [1, 2, 3]


def test_group_selection_should_reject_unknown_text_and_report_load_errors(
    qtbot, caplog
):
    store = SimpleNamespace(list_groups=lambda: [{"name": "Favorites", "group_id": 17}])
    dialog = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        state=SimpleNamespace(filter_store=store),
        group_id=17,
        lang=LangEn(),
    )
    qtbot.addWidget(dialog)
    assert dialog._group_combo is not None
    assert dialog._get_selected_group_id() == 17
    dialog._group_combo.setEditText("Unknown group")
    with pytest.raises(ValueError, match="Unknown group"):
        dialog._get_selected_group_id()
    dialog._group_combo.setEditText("")
    assert dialog._get_selected_group_id() is None

    def fail_to_load_groups():
        raise OSError("catalog is unavailable")

    failed_dialog = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        state=SimpleNamespace(
            filter_store=SimpleNamespace(list_groups=fail_to_load_groups)
        ),
        lang=LangEn(),
    )
    qtbot.addWidget(failed_dialog)
    assert failed_dialog._group_error_label is not None
    assert "catalog is unavailable" in failed_dialog._group_error_label.text()
    assert "catalog is unavailable" in caplog.text
    assert failed_dialog._name_edit is not None
    failed_dialog._name_edit.setText("Filter")
    failed_dialog._on_save()
    assert failed_dialog.result() == 0
    assert not hasattr(failed_dialog._state, "save_filter")
