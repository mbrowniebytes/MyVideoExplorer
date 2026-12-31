"""Tests for FilterCriteriaDialog: population, save validation, manual ordering."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.app.filter_save_payload import FilterSavePayload
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.folder_filter.filter_criteria_dialog import FilterCriteriaDialog


def make_filter_store(matches: list[dict] | None = None):
    """A fake filter_store with a no-op db_filter (preview completes with [])."""
    store = MagicMock()
    store.list_groups.return_value = [
        {"name": "Movies", "group_id": 1},
        {"name": "Edited Recently", "group_id": 2},
    ]
    db_filter = MagicMock()
    db_filter.matching_videos.return_value = matches or []
    store.db_filter = db_filter
    return store


@pytest.fixture
def dialog(qtbot):
    widget = FilterCriteriaDialog(
        genres=["Drama"],
        media_configs=[{"path": "/mnt/movies", "label": "Movies"}],
        edit_mode=False,
        state=None,
    )
    qtbot.addWidget(widget)
    return widget


def test_constructor_add_mode_builds_empty_form(dialog):
    assert dialog._name_edit is not None
    assert dialog._name_edit.text() == ""
    assert dialog._filter_table is not None
    # placeholder span row present
    assert dialog._filter_table.columnSpan(0, 0) > 1
    assert not dialog._copy_button.isVisibleTo(dialog)


def test_initial_filters_populate_table(qtbot):
    dlg = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        edit_mode=True,
        filter_name="My Filter",
        filters=[
            {"filter": "Title", "value": "star"},
            {"filter": "Year", "value": "1977"},
        ],
        state=None,
    )
    qtbot.addWidget(dlg)
    assert dlg._name_edit is not None
    assert dlg._filter_table is not None
    assert dlg._name_edit.text() == "My Filter"
    assert dlg._filter_table.collect_filters() == [
        {"filter": "Title", "value": "star"},
        {"filter": "Year", "value": "1977"},
    ]


def test_original_name_property(qtbot):
    dlg = FilterCriteriaDialog(
        genres=[], media_configs=[], edit_mode=True, filter_name="orig", state=None
    )
    qtbot.addWidget(dlg)
    assert dlg.original_name == "orig"


def test_group_combo_excludes_settings_only_group(qtbot):
    dlg = FilterCriteriaDialog(genres=[], media_configs=[], edit_mode=True, state=None)
    qtbot.addWidget(dlg)
    store = make_filter_store()
    # attach store via state duck-typing
    dlg._state = MagicMock()
    dlg._state.filter_store = store
    dlg._populate_group_combo()
    group_combo = dlg._group_combo
    assert group_combo is not None
    texts = [group_combo.itemText(i) for i in range(group_combo.count())]
    assert "Movies" in texts
    assert "Edited Recently" not in texts


def test_get_selected_group_id_round_trip(qtbot):
    dlg = FilterCriteriaDialog(
        genres=[], media_configs=[], edit_mode=True, state=None, group_id=1
    )
    qtbot.addWidget(dlg)
    dlg._state = MagicMock()
    dlg._state.filter_store = make_filter_store()
    dlg._populate_group_combo()
    assert dlg._get_selected_group_id() == 1
    combo = dlg._group_combo
    assert combo is not None
    combo.setCurrentIndex(0)  # none
    assert dlg._get_selected_group_id() is None


def test_get_selected_group_id_raises_when_load_failed(qtbot):
    dlg = FilterCriteriaDialog(genres=[], media_configs=[], edit_mode=True, state=None)
    qtbot.addWidget(dlg)
    dlg._group_load_failed = True
    dlg._group_load_error = "boom"
    with pytest.raises(ValueError, match="boom"):
        dlg._get_selected_group_id()


def test_on_save_blocked_without_name(dialog, qtbot):
    dialog._on_save()
    assert dialog.result() != 1  # rejected (no accept)
    assert dialog._name_edit.property("validation_error") is True

    dialog._name_edit.setText("Named Filter")
    assert dialog._name_edit.property("validation_error") is False


def test_on_save_emits_saved_signal(dialog, qtbot):
    dialog._name_edit.setText("New Filter")
    dialog._filter_table.add_filter("Title", "foo")
    captured = {}
    dialog.saved.connect(lambda payload: captured.update(payload=payload))
    dialog._on_save()
    save = captured["payload"].data
    assert isinstance(save, FilterSavePayload)
    assert save.name == "New Filter"
    assert save.filters == [{"filter": "Title", "value": "foo"}]
    assert save.sort_option == "default"
    assert dialog.result() == 1  # accepted


def test_on_save_with_invalid_name_shows_warning(dialog, monkeypatch):
    dialog._name_edit.setText("bad/name")
    warned = {}
    monkeypatch.setattr(
        "MyVideoExplorer.folder_filter.filter_criteria_dialog.QMessageBox.warning",
        lambda *a, **k: warned.setdefault("called", True),
    )
    dialog._on_save()
    assert warned.get("called")
    assert dialog.result() != 1


def test_on_copy_filter_emits_copy_requested(dialog):
    dialog._name_edit.setText("Original")
    dialog._filter_table.add_filter("Year", "1999")
    captured: list[SignalPayload] = []
    dialog.copy_requested.connect(captured.append)
    dialog._on_copy_filter()
    save = captured[0].data
    assert isinstance(save, FilterSavePayload)
    assert save.name == "Original - Copy"
    assert save.filters == [{"filter": "Year", "value": "1999"}]
    assert dialog.result() == 1


def test_save_payload_carries_full_save_state(qtbot):
    """End-to-end save flow: every FilterSavePayload field populated from dialog UI."""
    store = make_filter_store([])
    state = SimpleNamespace(filter_store=store)
    dlg = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        edit_mode=True,
        filter_name="Alpha",
        sort_option="manual",
        manual_items=[{"media_folder": "/a", "media_id": 1, "rel_path": "x.mkv"}],
        group_id=1,
        is_visible=False,
        state=state,
    )
    qtbot.addWidget(dlg)
    assert dlg._filter_table is not None
    assert dlg._name_edit is not None
    dlg._name_edit.setText("Alpha Renamed")
    dlg._filter_table.add_filter("Title", "foo")
    # settle the manual-mode preview worker so _prepare_emit allows the save
    qtbot.waitUntil(lambda: dlg._results_complete, timeout=5000)
    captured: list[SignalPayload] = []
    dlg.saved.connect(captured.append)
    dlg._on_save()
    assert captured, "save signal should fire once preview completes"
    save = captured[0].data
    assert isinstance(save, FilterSavePayload)
    assert save.name == "Alpha Renamed"
    assert save.filters == [{"filter": "Title", "value": "foo"}]
    assert save.sort_option == "manual"
    assert save.manual_items[0]["media_id"] == 1
    assert save.group_id == 1
    assert save.is_visible is False


def test_copy_payload_keeps_name_suffix_and_visibility(qtbot):
    """Copy flow emits "<name> - Copy" and preserves is_visible/group_id."""
    dlg = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        edit_mode=True,
        filter_name="Alpha",
        is_visible=False,
        state=None,
    )
    qtbot.addWidget(dlg)
    assert dlg._filter_table is not None
    dlg._filter_table.add_filter("Folder", "/movies")
    captured: list[SignalPayload] = []
    dlg.copy_requested.connect(captured.append)
    dlg._on_copy_filter()
    save = captured[0].data
    assert isinstance(save, FilterSavePayload)
    assert save.name == "Alpha - Copy"
    assert save.is_visible is False
    assert save.filters == [{"filter": "Folder", "value": "/movies"}]


def test_on_delete_emits_deleted_with_original_name(qtbot):
    dlg = FilterCriteriaDialog(
        genres=[], media_configs=[], edit_mode=True, filter_name="Kill Me", state=None
    )
    qtbot.addWidget(dlg)
    name_edit = dlg._name_edit
    assert name_edit is not None
    name_edit.setText("Renamed")
    captured: list[str] = []
    dlg.deleted.connect(captured.append)
    dlg._on_delete()
    assert captured == ["Kill Me"]
    assert dlg.result() != 1  # rejected


def test_readonly_mode_hides_copy_and_shows_edit_signal(qtbot):
    dlg = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        edit_mode=True,
        readonly=True,
        filter_name="View Only",
        state=None,
    )
    qtbot.addWidget(dlg)
    assert not dlg._copy_button.isVisibleTo(dlg)
    captured: list[str] = []
    dlg.edit_requested.connect(captured.append)
    dlg.edit_requested.emit(dlg._filter_name)
    assert captured == ["View Only"]


def test_set_filter_data_updates_fields_and_table(dialog, qtbot):
    dialog.set_filter_data(
        filter_name="Updated",
        filters=[{"filter": "Folder", "value": "/a/b"}],
        sort_option="a_z",
        group_id=None,
        is_visible=False,
    )
    assert dialog._name_edit.text() == "Updated"
    assert dialog._sort_option == "a_z"
    assert dialog._filter_table.collect_filters() == [
        {"filter": "Folder", "value": "/a/b"}
    ]
    assert dialog._is_visible is False


def test_manual_mode_reorders_missing_matches_last(qtbot):
    old_items = [
        {"media_folder": "/a", "media_id": 1, "rel_path": "x.mkv", "title": "X"},
        {"media_folder": "/a", "media_id": 2, "rel_path": "y.mkv", "title": "Y"},
    ]
    matches = [
        {
            "media_folder": "/a",
            "media_id": 2,
            "file_path": "/a/y.mkv",
            "title": "Y",
            "rel_path": "y.mkv",
        },
        {
            "media_folder": "/b",
            "media_id": 9,
            "file_path": "/b/z.mkv",
            "title": "Z",
            "rel_path": "z.mkv",
        },
    ]
    dlg = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        edit_mode=True,
        sort_option="manual",
        manual_items=old_items,
        filters=[{"filter": "Title", "value": "t"}],
        state=None,
    )
    qtbot.addWidget(dlg)
    dlg._complete_results(dlg._results_request_id, matches)
    identities = [(i["media_folder"], i["media_id"]) for i in dlg._result_items]
    # old order preserved (both now exist), new match appended
    assert identities == [("/a", 1), ("/a", 2), ("/b", 9)]
    assert dlg._result_items[0]["status"] == "missing"
    assert dlg._result_items[1]["status"] == "exists"
    # appended new match keeps its own fields from the worker result
    assert dlg._result_items[2]["media_id"] == 9


def test_move_by_swaps_neighbors(qtbot):
    dlg = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        edit_mode=True,
        sort_option="manual",
        manual_items=[
            {"media_folder": "/a", "media_id": 1, "rel_path": "x.mkv"},
            {"media_folder": "/a", "media_id": 2, "rel_path": "y.mkv"},
            {"media_folder": "/a", "media_id": 3, "rel_path": "z.mkv"},
        ],
        filters=[{"filter": "Title", "value": "t"}],
        state=None,
    )
    qtbot.addWidget(dlg)
    dlg._complete_results(dlg._results_request_id, [])
    # matches empty => _result_items stays as initial items
    assert len(dlg._result_items) == 3
    dlg._move_by({"media_folder": "/a", "media_id": 3}, -1)
    assert [(i["media_id"]) for i in dlg._result_items] == [1, 3, 2]
    dlg._move_by({"media_folder": "/a", "media_id": 1}, 1)
    assert [(i["media_id"]) for i in dlg._result_items] == [3, 1, 2]


def test_move_by_out_of_range_is_noop(qtbot):
    dlg = FilterCriteriaDialog(
        genres=[],
        media_configs=[],
        edit_mode=True,
        sort_option="manual",
        manual_items=[{"media_folder": "/a", "media_id": 1, "rel_path": "w.mkv"}],
        filters=[{"filter": "Title", "value": "t"}],
        state=None,
    )
    qtbot.addWidget(dlg)
    dlg._complete_results(dlg._results_request_id, [])
    dlg._move_by({"media_folder": "/a", "media_id": 1}, 1)  # target >= len
    dlg._move_by({"media_folder": "/nope", "media_id": 9}, -1)  # unknown row
    assert [(i["media_id"]) for i in dlg._result_items] == [1]


def test_stale_results_guard_ignores_old_request_ids(dialog):
    dialog._results_request_id = 5
    dialog._results_complete = False
    dialog._complete_results(4, [])
    assert not dialog._results_complete
    dialog._complete_results(5, [])
    assert dialog._results_complete


def test_fail_results_shows_error_label(dialog):
    dialog._results_request_id = 3
    dialog._fail_results(3, "db gone")
    assert not dialog._results_complete
    assert dialog._results_error_label is not None
    assert "db gone" in dialog._results_error_label.text()
    assert dialog._results_error_label.isVisibleTo(dialog)


def test_close_event_cancels_preview_worker(dialog, qtbot):
    worker = MagicMock()
    worker.isRunning.return_value = True
    dialog._preview_worker = worker
    dialog._results_request_id = 7
    dialog._cancel_preview_worker()
    worker.cancel.assert_called_once()
    assert dialog._preview_worker is None


def test_complete_results_requires_current_request_id(dialog):
    dialog._results_request_id = 10
    dialog._results_complete = False
    dialog._complete_results(9, [])
    assert not dialog._results_complete
    dialog._complete_results(10, [])
    assert dialog._results_complete
