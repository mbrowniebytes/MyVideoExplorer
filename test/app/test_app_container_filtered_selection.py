from __future__ import annotations

from threading import Event, Lock, Timer, get_ident
from unittest.mock import ANY, MagicMock

import pytest
from PySide6.QtCore import QObject

from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.app.app_interaction_handler import AppInteractionHandler
from MyVideoExplorer.app_operations.app_operation_coordinator import (
    AppOperationCoordinator,
)
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    MediaNavSearchCriteria,
)
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel


def _enable_operation_workers(container):
    container.window = QObject()
    handler = container.interaction_handler
    if not hasattr(container, "log_util"):
        container.log_util = MagicMock()
    if not hasattr(container, "media_nav_search_service"):
        container.media_nav_search_service = MagicMock()
    handler.log_util = container.log_util
    handler.media_nav_search_service = container.media_nav_search_service
    container.operation_coordinator = AppOperationCoordinator(
        on_search_started=handler._on_media_nav_search_started,
        on_search_result=handler._on_media_nav_search_result,
        on_search_error=handler._on_media_nav_search_error,
        on_playlist_result=handler._on_filtered_playlist_result,
        on_playlist_error=handler._on_filtered_playlist_error,
        log_error=container.log_util.error,
        parent=container.window,
    )
    handler.set_operation_coordinator(container.operation_coordinator)


def test_search_results_preserve_current_folder_when_present(qtbot):
    current_folder = "/media/Second"
    criteria = MediaNavSearchCriteria(query="second")
    items = [
        FileUtilModel(type="dir", name="First", full_path="/media/First"),
        FileUtilModel(type="dir", name="Second", full_path="/media/Second"),
    ]
    container = _make_query_container()
    container.controller = MagicMock()
    container.controller.state.current_folder = current_folder
    container.interaction_handler.controller = container.controller
    container.interaction_handler.media_nav_search_service.search.return_value = items
    results_populated = Event()
    container.folder_list.populate_view.side_effect = lambda _items: (
        results_populated.set()
    )

    container.interaction_handler._on_media_nav_search_requested(criteria)
    qtbot.waitUntil(results_populated.is_set)

    container.folder_list.populate_view.assert_called_once_with(items)
    container.folder_list.set_selected_folder.assert_called_once_with(current_folder)
    container.controller.set_current_folder.assert_not_called()
    container.file_list.refresh.assert_called_once_with(current_folder, force=True)
    container.image_list.refresh.assert_called_once_with(current_folder, force=True)
    assert container.interaction_handler._active_media_nav_search_criteria == criteria


@pytest.mark.parametrize("configured_player", [None, "vlc"])
def test_enqueue_playlist_uses_filtered_video_results(configured_player, qtbot):
    container = _make_query_container()
    container.folder_list.folder_list_view.count.return_value = 3
    folder_items = []
    for path in ("/media/Zulu", "/media/Alpha", "/media/Beta"):
        folder_item = MagicMock()
        folder_item.data.return_value = path
        folder_items.append(folder_item)
    container.folder_list.folder_list_view.item.side_effect = folder_items
    container.folder_nav_filters.filter_table.collect_filters.return_value = [
        {"filter": "genre", "value": "Action"}
    ]
    container.folder_nav_filters.collect_media_filters.return_value = [
        {"filter": "media", "value": ["/media/Movies"]}
    ]
    filtered_videos = [
        {"file_path": "/media/Zulu/First Movie.mkv"},
        {"file_path": "/media/Alpha/Nested/Second Movie.mp4"},
        {"file_path": "/media/Beta/Third Movie.mkv"},
        {"file_path": "/media/Hidden/Hidden Movie.mkv"},
    ]
    container.folder_nav_filters.db_filter.matching_videos.return_value = (
        filtered_videos
    )
    container.settings.settings_data_model.video_player_configs = (
        [
            {
                "is_default": True,
                "id": "vlc",
                "executable": "/players/vlc",
                "arguments": "--fullscreen",
            }
        ]
        if configured_player
        else []
    )
    playlist_enqueued = Event()
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        playlist_enqueued.set()
    )

    container.interaction_handler._enqueue_filtered_playlist()
    qtbot.waitUntil(playlist_enqueued.is_set)

    filters = [
        {"filter": "genre", "value": "Action"},
        {"filter": "media", "value": ["/media/Movies"]},
    ]
    container.folder_nav_filters.db_filter.matching_videos.assert_called_once_with(
        filters, cancellation=ANY
    )
    video_paths = [
        "/media/Zulu/First Movie.mkv",
        "/media/Alpha/Nested/Second Movie.mp4",
        "/media/Beta/Third Movie.mkv",
    ]
    if configured_player:
        container.video_player.enqueue_video_paths.assert_called_once_with(
            video_paths, "/players/vlc", "--fullscreen"
        )
    else:
        container.video_player.enqueue_video_paths.assert_called_once_with(video_paths)


def test_enqueue_playlist_intersects_visible_folders_with_quick_search_matches(qtbot):
    container = _make_query_container()
    visible_folders = ["/media/Movies/Alpha", "/media/Movies/Beta"]
    container.folder_list.folder_list_view.count.return_value = len(visible_folders)
    folder_items = []
    for path in visible_folders:
        folder_item = MagicMock()
        folder_item.data.return_value = path
        folder_items.append(folder_item)
    container.folder_list.folder_list_view.item.side_effect = folder_items
    saved_filter = {"filter": "genre", "value": "Drama"}
    media_filter = {"filter": "media", "value": ["/media/Movies"]}
    container.folder_nav_filters.filter_table.collect_filters.return_value = [
        saved_filter
    ]
    container.folder_nav_filters.collect_media_filters.return_value = [media_filter]
    container.folder_nav_filters.db_filter.matching_videos.return_value = [
        {"file_path": "/media/Movies/Alpha/First.mkv"},
        {"file_path": "/media/Movies/Beta/Second.mkv"},
    ]
    criteria = MediaNavSearchCriteria(query="first", name_field="file_name")
    container.interaction_handler._active_media_nav_search_criteria = criteria
    container.media_nav_search_service.matching_file_paths.return_value = {
        "/media/Movies/Alpha/First.mkv"
    }
    container.settings.settings_data_model.video_player_configs = []
    playlist_enqueued = Event()
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        playlist_enqueued.set()
    )

    container.interaction_handler._enqueue_filtered_playlist()
    qtbot.waitUntil(playlist_enqueued.is_set)

    container.media_nav_search_service.matching_file_paths.assert_called_once_with(
        criteria, cancellation=ANY
    )
    container.folder_nav_filters.db_filter.matching_videos.assert_called_once_with(
        [saved_filter, media_filter], cancellation=ANY
    )
    container.video_player.enqueue_video_paths.assert_called_once_with(
        ["/media/Movies/Alpha/First.mkv"]
    )


def test_enqueue_playlist_with_no_visible_results_uses_an_empty_list(qtbot):
    container = _make_query_container()
    container.folder_list.folder_list_view.count.return_value = 0
    container.folder_nav_filters.filter_table.collect_filters.return_value = []
    container.folder_nav_filters.collect_media_filters.return_value = []
    container.folder_nav_filters.db_filter.matching_videos.return_value = [
        {"file_path": "/media/Hidden/Movie.mkv"}
    ]
    container.settings.settings_data_model.video_player_configs = []
    playlist_enqueued = Event()
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        playlist_enqueued.set()
    )

    container.interaction_handler._enqueue_filtered_playlist()
    qtbot.waitUntil(playlist_enqueued.is_set)

    container.video_player.enqueue_video_paths.assert_called_once_with([])


def _make_query_container():
    container = AppContainer.__new__(AppContainer)
    container.log_util = MagicMock()
    container.controller = MagicMock()
    container.controller.state.current_folder = ""
    container.folder_list = MagicMock()
    container.folder_list.folder_list_view.count.return_value = 0
    container.folder_list.media_nav_search = MagicMock()
    container.image_list = MagicMock()
    container.file_list = MagicMock()
    container.folder_nav = MagicMock()
    container.folder_nav_filters = MagicMock()
    container.media_info = MagicMock()
    container.media_info_side_view = MagicMock()
    container.media_info_tabs = MagicMock()
    container.db_play_history = MagicMock()
    container.settings = MagicMock()
    container.settings.settings_data_model.video_player_configs = []
    container.video_player = MagicMock()
    container.media_nav_search_service = MagicMock()
    container.interaction_handler = AppInteractionHandler(
        controller=container.controller,
        db_play_history=container.db_play_history,
        file_list=container.file_list,
        folder_list=container.folder_list,
        folder_nav=container.folder_nav,
        folder_nav_filters=container.folder_nav_filters,
        image_list=container.image_list,
        log_util=container.log_util,
        media_info=container.media_info,
        media_info_side_view=container.media_info_side_view,
        media_info_tabs=container.media_info_tabs,
        media_nav_search_service=container.media_nav_search_service,
        settings=container.settings,
        video_player=container.video_player,
    )
    _enable_operation_workers(container)
    return container


def test_media_navigation_search_runs_database_query_off_ui_thread(qtbot):
    container = _make_query_container()
    query_threads = []
    ui_threads = []
    container.folder_list.populate_view.side_effect = lambda _items: ui_threads.append(
        get_ident()
    )
    container.media_nav_search_service.search.side_effect = (
        lambda _criteria, cancellation: query_threads.append(get_ident()) or []
    )
    criteria = MediaNavSearchCriteria(query="movie")

    try:
        container.interaction_handler._on_media_nav_search_requested(criteria)
        qtbot.waitUntil(lambda: bool(query_threads and ui_threads), timeout=3000)
        assert query_threads[0] != get_ident()
        assert ui_threads == [get_ident()]
    finally:
        close_operation_workers = getattr(container, "close_operation_workers", None)
        if close_operation_workers is not None:
            close_operation_workers()


def test_playlist_database_query_runs_off_ui_thread(qtbot):
    container = _make_query_container()
    query_threads = []
    ui_threads = []
    container.folder_nav_filters.filter_table.collect_filters.return_value = []
    container.folder_nav_filters.collect_media_filters.return_value = []

    def matching_videos(_filters, cancellation):
        query_threads.append(get_ident())
        return []

    container.folder_nav_filters.db_filter.matching_videos.side_effect = matching_videos
    container.settings.settings_data_model.video_player_configs = []
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        ui_threads.append(get_ident())
    )

    try:
        container.interaction_handler._enqueue_filtered_playlist()
        qtbot.waitUntil(lambda: bool(query_threads and ui_threads), timeout=3000)
        assert query_threads[0] != get_ident()
        assert ui_threads == [get_ident()]
    finally:
        close_operation_workers = getattr(container, "close_operation_workers", None)
        if close_operation_workers is not None:
            close_operation_workers()


def test_stale_media_search_result_does_not_replace_newer_results(qtbot):
    container = _make_query_container()
    first_started = Event()
    release_first = Event()
    old_item = FileUtilModel(type="dir", name="Old", full_path="/media/Old")
    new_item = FileUtilModel(type="dir", name="New", full_path="/media/New")

    def search(criteria, cancellation):
        if criteria.query == "old":
            first_started.set()
            release_first.wait(2)
            return [old_item]
        return [new_item]

    container.media_nav_search_service.search.side_effect = search

    try:
        container.interaction_handler._on_media_nav_search_requested(
            MediaNavSearchCriteria(query="old")
        )
        assert first_started.wait(1)
        container.interaction_handler._on_media_nav_search_requested(
            MediaNavSearchCriteria(query="new")
        )
        qtbot.waitUntil(lambda: container.folder_list.populate_view.called)
        release_first.set()
        qtbot.waitUntil(
            lambda: container.operation_coordinator.active_worker_count == 0
        )

        container.folder_list.populate_view.assert_called_once_with([new_item])
        assert (
            container.interaction_handler._active_media_nav_search_criteria.query
            == "new"
        )
    finally:
        release_first.set()
        container.close_operation_workers()


def test_normal_filter_results_clear_superseded_search_status(qtbot):
    container = _make_query_container()
    query_started = Event()
    release_query = Event()
    container.media_nav_search_service.search.side_effect = (
        lambda _criteria, cancellation: (
            query_started.set(),
            release_query.wait(2),
            [],
        )[-1]
    )

    try:
        container.interaction_handler._on_media_nav_search_requested(
            MediaNavSearchCriteria(query="movie")
        )
        assert query_started.wait(1)

        container.interaction_handler._on_filtered_items([])

        container.folder_list.media_nav_search.show_error.assert_called_with("")
        assert container.interaction_handler._active_media_nav_search_criteria is None
    finally:
        release_query.set()
        container.close_operation_workers()


def test_stale_playlist_query_does_not_enqueue_after_newer_request(qtbot):
    container = _make_query_container()
    container.folder_list.folder_list_view.count.return_value = 1
    folder_item = MagicMock()
    folder_item.data.return_value = "/media/Movies"
    container.folder_list.folder_list_view.item.return_value = folder_item
    container.folder_nav_filters.filter_table.collect_filters.return_value = []
    container.folder_nav_filters.collect_media_filters.return_value = []
    first_started = Event()
    release_first = Event()
    query_lock = Lock()
    query_count = 0

    def matching_videos(_filters, cancellation):
        nonlocal query_count
        with query_lock:
            query_count += 1
            query_number = query_count
        if query_number == 1:
            first_started.set()
            release_first.wait(2)
            return [{"file_path": "/media/Movies/Old.mkv"}]
        return [{"file_path": "/media/Movies/New.mkv"}]

    container.folder_nav_filters.db_filter.matching_videos.side_effect = matching_videos
    container.settings.settings_data_model.video_player_configs = []

    try:
        container.interaction_handler._enqueue_filtered_playlist()
        assert first_started.wait(1)
        container.interaction_handler._enqueue_filtered_playlist()
        qtbot.waitUntil(lambda: container.video_player.enqueue_video_paths.called)
        release_first.set()
        qtbot.waitUntil(
            lambda: container.operation_coordinator.active_worker_count == 0
        )

        container.video_player.enqueue_video_paths.assert_called_once_with(
            ["/media/Movies/New.mkv"]
        )
    finally:
        release_first.set()
        container.close_operation_workers()


def test_operation_worker_errors_are_reported_on_ui_thread(qtbot):
    container = _make_query_container()
    error_threads = []
    container.folder_list.media_nav_search.show_error.side_effect = lambda _message: (
        error_threads.append(get_ident())
    )
    container.media_nav_search_service.search.side_effect = RuntimeError(
        "database unavailable"
    )

    try:
        container.interaction_handler._on_media_nav_search_requested(
            MediaNavSearchCriteria(query="movie")
        )
        qtbot.waitUntil(lambda: bool(error_threads))

        assert error_threads == [get_ident()]
        container.folder_list.media_nav_search.show_error.assert_called_once_with(
            "Search failed: database unavailable"
        )
    finally:
        container.close_operation_workers()


def test_shutdown_cancels_in_flight_search_without_updating_widgets(qtbot):
    container = _make_query_container()
    query_started = Event()
    release_query = Event()
    container.media_nav_search_service.search.side_effect = (
        lambda _criteria, cancellation: (
            query_started.set(),
            release_query.wait(2),
            [],
        )[-1]
    )

    container.interaction_handler._on_media_nav_search_requested(
        MediaNavSearchCriteria(query="movie")
    )
    assert query_started.wait(1)
    release_timer = Timer(0.05, release_query.set)
    release_timer.start()
    container.close_operation_workers()
    release_timer.join()
    qtbot.wait(20)

    assert container.operation_coordinator.active_worker_count == 0
    container.folder_list.populate_view.assert_not_called()


def test_shutdown_waits_for_worker_after_grace_timeout(monkeypatch):
    container = _make_query_container()
    query_started = Event()
    release_query = Event()
    container.media_nav_search_service.search.side_effect = (
        lambda _criteria, cancellation: (
            query_started.set(),
            release_query.wait(2),
            [],
        )[-1]
    )
    container.interaction_handler._on_media_nav_search_requested(
        MediaNavSearchCriteria(query="movie")
    )
    assert query_started.wait(1)
    monkeypatch.setattr(
        "MyVideoExplorer.app_operations.app_operation_coordinator."
        "OPERATION_WORKER_SHUTDOWN_TIMEOUT_MS",
        100,
    )
    release_timer = Timer(0.25, release_query.set)
    release_timer.start()

    container.close_operation_workers()
    release_timer.join()

    assert container.operation_coordinator.active_worker_count == 0
    container.log_util.error.assert_called_once()


def test_app_container_close_should_cancel_image_scans():
    container = AppContainer.__new__(AppContainer)
    container._closed = False
    container.close_scan_workers = MagicMock()
    container.close_filter_query_worker = MagicMock()
    container.close_operation_workers = MagicMock()
    container.image_list = MagicMock()

    container.close()

    container.image_list.close_image_scans.assert_called_once_with()
