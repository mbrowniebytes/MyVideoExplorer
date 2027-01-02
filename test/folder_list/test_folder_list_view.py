from __future__ import annotations

import gc
from threading import Event, Lock
from unittest.mock import MagicMock, patch

import pytest
import shiboken6
from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtGui import QColor

from MyVideoExplorer.folder_list.folder_accessibility_check import (
    FolderAccessibilityCheck,
)
from MyVideoExplorer.folder_list.folder_list_view import FolderListView
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel


def _folders(count: int) -> list[FileUtilModel]:
    return [
        FileUtilModel(type="dir", name=f"Folder {i}", full_path=f"/root/Folder {i}")
        for i in range(count)
    ]


class TestFolderListView:
    @pytest.fixture
    def view(self, qtbot):
        widget = FolderListView(log_util=MagicMock(), lang=LangEn())
        qtbot.addWidget(widget)
        return widget

    def test_loading_state_should_use_language_catalog(self, view):
        view.lang.ui.folder_list.loading = "Localized loading"

        view.show_loading_state()

        assert "Localized loading" in view.item(0).text()

    def test_empty_states_should_use_language_catalog(self, view):
        strings = view.lang.ui.folder_list
        strings.empty_state = "Localized empty state"
        strings.empty_state_under_root = "Localized empty state under {root}"

        view.show_empty_state()
        assert view.item(0).text() == "Localized empty state"

        view.show_empty_state("/root/empty")
        assert view.item(0).text() == "Localized empty state under /root/empty"

    def test_clear_items_with_items_should_hand_items_back_to_python(self, view):
        view.populate_view(_folders(3))
        view.setCurrentRow(1)
        items = [view.item(row) for row in range(view.count())]

        view.clear_items()

        assert view.count() == 0
        assert view.currentRow() == -1
        # Detached from the list, so Python (not Qt) deletes them
        assert all(shiboken6.isValid(item) for item in items)
        assert all(item.listWidget() is None for item in items)

    def test_rebuild_states_should_not_use_qlistwidget_clear(self, view):
        # QListWidget.clear() left stale item wrappers that crashed the app
        with patch.object(view, "clear", side_effect=AssertionError("clear used")):
            view.populate_view(_folders(2))
            view.show_loading_state(["/root"])
            view.show_empty_state(message="Nothing here")
            view.populate_view(_folders(2))

        assert view.count() == 2

    def test_populate_view_preserves_saved_filter_sort_order(self, view):
        view.populate_view(
            [
                FileUtilModel(
                    type="dir",
                    name="Alpha",
                    full_path="/root/Alpha",
                    sort_index=1,
                ),
                FileUtilModel(
                    type="dir",
                    name="Zulu",
                    full_path="/root/Zulu",
                    sort_index=0,
                ),
            ],
            sort_option="filter_sort",
        )

        assert [
            view.item(row).data(Qt.ItemDataRole.UserRole) for row in range(view.count())
        ] == ["/root/Zulu", "/root/Alpha"]

    def test_populate_view_default_sort_should_use_a_to_z(self, view):
        view.populate_view(
            [
                FileUtilModel(
                    type="dir",
                    name="Alpha",
                    full_path="/root/Alpha",
                    sort_index=1,
                ),
                FileUtilModel(
                    type="dir",
                    name="Zulu",
                    full_path="/root/Zulu",
                    sort_index=0,
                ),
            ]
        )

        assert [
            view.item(row).data(Qt.ItemDataRole.UserRole) for row in range(view.count())
        ] == ["/root/Alpha", "/root/Zulu"]

    @pytest.mark.parametrize(
        ("sort_option", "expected_paths"),
        [
            ("default", ["/root/Alpha", "/root/Alpha/Child", "/root/Zulu"]),
            (
                "last_played",
                ["/root/Zulu", "/root/Alpha/Child", "/root/Alpha"],
            ),
            (
                "qty_played",
                ["/root/Zulu", "/root/Alpha/Child", "/root/Alpha"],
            ),
            (
                "filter_sort",
                ["/root/Zulu", "/root/Alpha/Child", "/root/Alpha"],
            ),
        ],
    )
    def test_populate_view_should_follow_each_sort_mode(
        self, view, sort_option, expected_paths
    ):
        view.populate_view(
            [
                FileUtilModel(
                    type="dir", name="Alpha", full_path="/root/Alpha", sort_index=2
                ),
                FileUtilModel(
                    type="dir",
                    name="Child",
                    full_path="/root/Alpha/Child",
                    depth=1,
                    sort_index=1,
                ),
                FileUtilModel(
                    type="dir", name="Zulu", full_path="/root/Zulu", sort_index=0
                ),
            ],
            sort_option=sort_option,
        )

        assert view.folder_paths() == expected_paths

    @pytest.mark.parametrize(
        "sort_option", ["default", "filter_sort", "last_played", "qty_played"]
    )
    def test_descending_order_should_reverse_each_sort_mode(self, view, sort_option):
        folders = [
            FileUtilModel(
                type="dir", name="Alpha", full_path="/root/Alpha", sort_index=2
            ),
            FileUtilModel(
                type="dir",
                name="Child",
                full_path="/root/Alpha/Child",
                depth=1,
                sort_index=1,
            ),
            FileUtilModel(
                type="dir", name="Zulu", full_path="/root/Zulu", sort_index=0
            ),
        ]

        view.populate_view(folders, sort_option=sort_option, sort_order="asc")
        ascending_paths = view.folder_paths()
        view.populate_view(folders, sort_option=sort_option, sort_order="desc")

        assert view.folder_paths() == list(reversed(ascending_paths))

    def test_populate_view_completion_should_receive_visible_folder_order(self, view):
        completed_items = []
        folders = [
            FileUtilModel(type="dir", name="Zulu", full_path="/root/Zulu"),
            FileUtilModel(type="dir", name="Alpha", full_path="/root/Alpha"),
        ]

        view.populate_view(folders, on_complete=completed_items.extend)

        assert [item.full_path for item in completed_items] == [
            "/root/Alpha",
            "/root/Zulu",
        ]

    @pytest.mark.parametrize(("step", "expected_row"), [(1, 0), (-1, 2)])
    def test_select_next_folder_without_selection_should_start_at_directional_edge(
        self, view, qtbot, step, expected_row
    ):
        view.populate_view(_folders(3))

        with qtbot.waitSignal(view.folder_selected) as blocker:
            view.select_next_folder(step)

        assert view.currentRow() == expected_row
        assert blocker.args[0].data == f"/root/Folder {expected_row}"

    def test_populate_view_missing_path_should_be_greyed_out_with_rescan_guidance(
        self, view, qtbot
    ):
        missing_path = "/root/Missing"
        view.lang.ui.folder_list.inaccessible_tooltip = "Localized rescan guidance"
        view.populate_view(
            [FileUtilModel(type="dir", name="Missing", full_path=missing_path)]
        )

        item = view.item(0)
        assert item is not None
        qtbot.waitUntil(lambda: item.foreground().color() == QColor("gray"))
        assert item.foreground().color() == QColor("gray")
        assert item.toolTip() == "Localized rescan guidance"

    def test_populate_view_should_not_wait_for_slow_accessibility_check(
        self, view, qtbot, monkeypatch
    ):
        check_started = Event()
        release_check = Event()

        def slow_check(_path: str) -> bool:
            check_started.set()
            release_check.wait(2)
            return False

        monkeypatch.setattr(FileUtils, "is_dir_accessible", slow_check)
        try:
            view.populate_view(_folders(1))

            assert view.folder_paths() == ["/root/Folder 0"]
            assert check_started.wait(1)
            assert view.item(0).foreground().color() != QColor("gray")
        finally:
            release_check.set()

        qtbot.waitUntil(lambda: view.item(0).foreground().color() == QColor("gray"))

    def test_shutdown_should_suppress_late_accessibility_results(
        self, view, qtbot, monkeypatch
    ):
        check_started = Event()
        release_check = Event()
        accessibility_style = MagicMock()

        def slow_check(_path: str) -> bool:
            check_started.set()
            release_check.wait(2)
            return False

        monkeypatch.setattr(FileUtils, "is_dir_accessible", slow_check)
        monkeypatch.setattr(view, "_set_accessibility_style", accessibility_style)
        view.populate_view(_folders(1))
        assert check_started.wait(1)

        try:
            assert not view.shutdown_accessibility_checks(timeout_ms=20)
        finally:
            release_check.set()

        qtbot.waitUntil(lambda: not view._accessibility_workers, timeout=1000)
        accessibility_style.assert_not_called()

    def test_shutdown_should_not_wait_for_unrelated_global_pool_work(self, view):
        check_started = Event()
        release_check = Event()
        check_finished = Event()

        def slow_check(_path: str) -> bool:
            check_started.set()
            release_check.wait(2)
            check_finished.set()
            return True

        unrelated_check = FolderAccessibilityCheck(
            0, ["/unrelated"], checker=slow_check
        )
        QThreadPool.globalInstance().start(unrelated_check)
        assert check_started.wait(1)

        try:
            assert view.shutdown_accessibility_checks(timeout_ms=20)
        finally:
            release_check.set()

        assert check_finished.wait(1)

    def test_stale_accessibility_result_should_not_style_refreshed_rows(
        self, view, qtbot, monkeypatch
    ):
        first_check_started = Event()
        release_first_check = Event()
        second_check_finished = Event()
        first_check_finished = Event()
        check_lock = Lock()
        checks = 0

        def changing_check(_path: str) -> bool:
            nonlocal checks
            with check_lock:
                checks += 1
                check_number = checks
            if check_number == 1:
                first_check_started.set()
                release_first_check.wait(2)
                first_check_finished.set()
                return False
            second_check_finished.set()
            return True

        monkeypatch.setattr(FileUtils, "is_dir_accessible", changing_check)
        folders = [FileUtilModel("dir", "Folder", "/root/Folder")]
        view.populate_view(folders)
        assert first_check_started.wait(1)

        view.populate_view(folders)
        assert not second_check_finished.wait(0.05)

        release_first_check.set()
        assert first_check_finished.wait(1)
        qtbot.waitUntil(second_check_finished.is_set, timeout=1000)
        qtbot.waitUntil(lambda: view._accessibility_workers == {}, timeout=1000)
        assert view.item(0).foreground().color() != QColor("gray")

    def test_repeated_refreshes_coalesce_obsolete_accessibility_checks(
        self, view, qtbot, monkeypatch
    ):
        first_check_started = Event()
        release_first_check = Event()
        heartbeat: list[bool] = []
        check_lock = Lock()
        checked_paths: list[str] = []

        def delayed_check(path: str) -> bool:
            with check_lock:
                checked_paths.append(path)
            if len(checked_paths) == 1:
                first_check_started.set()
                release_first_check.wait(2)
            return path.endswith("Folder 49")

        monkeypatch.setattr(FileUtils, "is_dir_accessible", delayed_check)
        pool = view._accessibility_thread_pool
        original_thread_count = pool.maxThreadCount()
        pool.setMaxThreadCount(1)
        timer = QTimer(view)
        timer.timeout.connect(lambda: heartbeat.append(True))
        timer.start(5)
        try:
            view.populate_view(_folders(1))
            assert first_check_started.wait(1)
            for index in range(1, 50):
                view.populate_view(
                    [
                        FileUtilModel(
                            type="dir",
                            name=f"Folder {index}",
                            full_path=f"/root/Folder {index}",
                        )
                    ]
                )
            qtbot.wait(150)

            assert len(view._accessibility_workers) == 1
            assert view._pending_accessibility_request is not None
            assert heartbeat
        finally:
            release_first_check.set()
            pool.waitForDone(1000)
            pool.setMaxThreadCount(original_thread_count)

        qtbot.waitUntil(
            lambda: (
                not view._accessibility_workers
                and view._pending_accessibility_request is None
            ),
            timeout=1000,
        )
        assert len(checked_paths) == 2
        assert checked_paths[-1] == "/root/Folder 49"
        assert view.item(0).toolTip() == ""

    def test_repeated_loading_and_populate_with_gc_should_keep_items_consistent(
        self, view
    ):
        # Mirrors a filter save: loading state twice, then repopulate
        for _ in range(25):
            view.show_loading_state(["/root"])
            view.show_loading_state(["/root"])
            view.populate_view(_folders(5))
            view.set_selected_folder("/root/Folder 2")
            gc.collect()

        assert view.count() == 5
        assert view.currentRow() == 2
        assert view.item(4).data(Qt.ItemDataRole.UserRole) == "/root/Folder 4"
