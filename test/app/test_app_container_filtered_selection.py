from __future__ import annotations

from threading import Event, Lock, Timer, get_ident
from unittest.mock import ANY, MagicMock

import pytest
from PySide6.QtCore import QObject

from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app.app_query_dispatcher import AppQueryDispatcher
from MyVideoExplorer.app.app_query_worker import AppQueryWorker
from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.folder_list.media_nav_search import MediaNavSearchCriteria
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.utils.file_util_model import FileUtilModel


def _enable_query_workers(container):
    container.window = QObject()
    container._query_dispatcher = AppQueryDispatcher(container, container.window)
    container._query_workers = {}
    container._query_shutdown = False
    container._latest_search_request_id = 0
    container._latest_playlist_request_id = 0
    if not hasattr(container, "media_nav_search_service"):
        container.media_nav_search_service = MagicMock()


@pytest.mark.parametrize(
    ("current_folder", "items", "expected_folder"),
    [
        (
            "/media/Second",
            [
                FileUtilModel(type="dir", name="First", full_path="/media/First"),
                FileUtilModel(type="dir", name="Second", full_path="/media/Second"),
            ],
            "/media/Second",
        ),
        (
            "/media/Removed",
            [
                FileUtilModel(type="dir", name="Second", full_path="/media/Second"),
                FileUtilModel(type="dir", name="First", full_path="/media/First"),
            ],
            "/media/First",
        ),
        (
            "",
            [FileUtilModel(type="dir", name="First", full_path="/media/First")],
            "/media/First",
        ),
    ],
)
def test_filtered_items_preserve_selection_or_choose_first_folder(
    current_folder, items, expected_folder
):
    container = AppContainer.__new__(AppContainer)
    container.controller = MagicMock()
    container.controller.state.current_folder = current_folder
    container.folder_list = MagicMock()
    container.settings = MagicMock()
    container.settings.settings_data_model.auto_select_folder = (
        "auto_select_prior_folder"
    )
    container.settings.settings_data_model.prior_folder = "/media/SavedPrior"
    container.log_util = MagicMock()
    container.image_list = MagicMock()
    container.file_list = MagicMock()

    container._on_filtered_items(items)

    container.folder_list.populate_view.assert_called_once_with(items)
    container.folder_list.set_selected_folder.assert_called_once_with(expected_folder)
    if expected_folder == current_folder:
        container.controller.set_current_folder.assert_not_called()
    else:
        container.controller.set_current_folder.assert_called_once_with(
            expected_folder, force=True
        )
    container.file_list.refresh.assert_called_once_with(
        expected_folder, force=expected_folder == current_folder
    )
    container.image_list.refresh.assert_called_once_with(
        expected_folder, force=expected_folder == current_folder
    )
    container.image_list.update_image_from_folder.assert_not_called()


def test_search_results_preserve_current_folder_when_present(qtbot):
    current_folder = "/media/Second"
    criteria = MediaNavSearchCriteria(query="second")
    items = [
        FileUtilModel(type="dir", name="First", full_path="/media/First"),
        FileUtilModel(type="dir", name="Second", full_path="/media/Second"),
    ]
    container = AppContainer.__new__(AppContainer)
    container.controller = MagicMock()
    container.controller.state.current_folder = current_folder
    container.folder_list = MagicMock()
    container.log_util = MagicMock()
    container.image_list = MagicMock()
    container.file_list = MagicMock()
    container.media_nav_search_service = MagicMock()
    container.media_nav_search_service.search.return_value = items
    _enable_query_workers(container)
    results_populated = Event()
    container.folder_list.populate_view.side_effect = lambda _items: (
        results_populated.set()
    )

    container._on_media_nav_search_requested(criteria)
    qtbot.waitUntil(results_populated.is_set)

    container.folder_list.populate_view.assert_called_once_with(items)
    container.folder_list.set_selected_folder.assert_called_once_with(current_folder)
    container.controller.set_current_folder.assert_not_called()
    container.file_list.refresh.assert_called_once_with(current_folder, force=True)
    container.image_list.refresh.assert_called_once_with(current_folder, force=True)
    assert container._active_media_nav_search_criteria == criteria


def test_filtered_items_without_folders_clears_current_selection():
    container = AppContainer.__new__(AppContainer)
    container.controller = MagicMock()
    container.controller.state.current_folder = "/media/Current"

    def clear_current_folder(folder_path, force=False):
        container.controller.state.prior_folder = (
            container.controller.state.current_folder
        )
        container.controller.state.current_folder = folder_path

    container.controller.set_current_folder.side_effect = clear_current_folder
    container.folder_list = MagicMock()
    container.log_util = MagicMock()
    container.image_list = MagicMock()
    container.file_list = MagicMock()

    container._on_filtered_items([])
    container._on_filtered_items([])

    assert container.folder_list.populate_view.call_count == 2
    container.controller.set_current_folder.assert_called_once_with("", force=True)
    assert container.controller.state.current_folder == ""
    assert container.controller.state.prior_folder == "/media/Current"
    container.image_list.update_image_from_folder.assert_not_called()


def test_empty_folder_selection_clears_all_media_context():
    container = AppContainer.__new__(AppContainer)
    container.controller = MagicMock()
    container.controller.state.current_folder = ""
    container.controller.state.current_tab = MediaInfoTab.MEDIA
    container.folder_list = MagicMock()
    container.folder_list.folder_list_view.property.return_value = "/media/Old"
    container.log_util = MagicMock()
    container.file_list = MagicMock()
    container.image_list = MagicMock()
    container.image_list.selected_image_path = ""
    container.video_player = MagicMock()
    container.video_player.video_finder.find_associated_video.return_value = None
    container.media_info_side_view = MagicMock()
    container.media_info = MagicMock()
    container.media_info.folder_path = "/media/Old"

    container._on_folder_selected("")

    container.folder_list.set_selected_folder.assert_called_once_with("")
    container.file_list.refresh.assert_called_once_with("")
    container.image_list.refresh.assert_called_once_with("")
    container.video_player.set_folder_path.assert_called_once_with("")
    container.video_player.video_finder.find_associated_video.assert_called_once_with(
        ""
    )
    container.media_info_side_view.set_media_file_path.assert_called_once_with(None)
    container.media_info.set_image_path.assert_called_once_with("")
    container.media_info.refresh.assert_called_once_with("", MediaInfoTab.MEDIA)


def test_empty_filtered_results_clear_context_through_controller_signal():
    signals = SignalRegistry()
    controller = AppController(MagicMock(), signals)
    controller.state.current_folder = "/media/Current"
    controller.state.current_file = "/media/Current/poster.jpg"
    controller.state.current_image = "/media/Current/poster.jpg"
    controller.state.current_tab = MediaInfoTab.SETTINGS

    container = AppContainer.__new__(AppContainer)
    container.controller = controller
    container.folder_list = MagicMock()
    container.folder_list.folder_list_view.property.return_value = "/media/Current"
    container.file_list = MagicMock()
    container.image_list = MagicMock()
    container.image_list.selected_image_path = ""
    container.video_player = MagicMock()
    container.video_player.video_finder.find_associated_video.return_value = None
    container.media_info_side_view = MagicMock()
    container.media_info = MagicMock()
    container.media_info.folder_path = "/media/Current"
    container.log_util = MagicMock()
    signals.selected_folder_changed.connect(
        lambda payload: container._on_folder_selected(payload.data)
    )

    container._on_filtered_items([])

    assert controller.state.current_folder == ""
    assert controller.state.prior_folder == "/media/Current"
    assert controller.state.current_file == ""
    assert controller.state.current_image == ""
    container.file_list.refresh.assert_called_once_with("")
    container.image_list.refresh.assert_called_once_with("")
    container.video_player.set_folder_path.assert_called_once_with("")
    container.media_info.set_image_path.assert_called_once_with("")
    container.media_info.refresh.assert_called_once_with("", MediaInfoTab.SETTINGS)


def test_playback_is_ignored_without_a_selected_folder():
    container = AppContainer.__new__(AppContainer)
    container.controller = MagicMock()
    container.controller.state.current_folder = ""
    container.settings = MagicMock()
    container.settings.settings_data_model.video_player_configs = [
        {"id": "vlc", "executable": "/players/vlc"}
    ]
    container.video_player = MagicMock()
    container.log_util = MagicMock()

    container._play_video_from_current_folder()
    container._play_video_with_configured_player("vlc")

    container.video_player.play_folder_with_external_app.assert_not_called()
    container.video_player.play_folder_with_player.assert_not_called()


@pytest.mark.parametrize("configured_player", [None, "vlc"])
def test_enqueue_playlist_uses_filtered_video_results(configured_player, qtbot):
    container = AppContainer.__new__(AppContainer)
    container.folder_list = MagicMock()
    container.folder_list.folder_list_view.count.return_value = 3
    folder_items = []
    for path in ("/media/Zulu", "/media/Alpha", "/media/Beta"):
        folder_item = MagicMock()
        folder_item.data.return_value = path
        folder_items.append(folder_item)
    container.folder_list.folder_list_view.item.side_effect = folder_items
    container.folder_nav_filters = MagicMock()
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
    container.settings = MagicMock()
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
    container.video_player = MagicMock()
    container.log_util = MagicMock()
    _enable_query_workers(container)
    playlist_enqueued = Event()
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        playlist_enqueued.set()
    )

    container._enqueue_filtered_playlist()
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
    container = AppContainer.__new__(AppContainer)
    container.folder_list = MagicMock()
    visible_folders = ["/media/Movies/Alpha", "/media/Movies/Beta"]
    container.folder_list.folder_list_view.count.return_value = len(visible_folders)
    folder_items = []
    for path in visible_folders:
        folder_item = MagicMock()
        folder_item.data.return_value = path
        folder_items.append(folder_item)
    container.folder_list.folder_list_view.item.side_effect = folder_items
    container.folder_nav_filters = MagicMock()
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
    container._active_media_nav_search_criteria = criteria
    container.media_nav_search_service = MagicMock()
    container.media_nav_search_service.matching_file_paths.return_value = {
        "/media/Movies/Alpha/First.mkv"
    }
    container.settings = MagicMock()
    container.settings.settings_data_model.video_player_configs = []
    container.video_player = MagicMock()
    container.log_util = MagicMock()
    _enable_query_workers(container)
    playlist_enqueued = Event()
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        playlist_enqueued.set()
    )

    container._enqueue_filtered_playlist()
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


def test_clearing_quick_search_resets_playlist_criteria_before_refresh():
    container = AppContainer.__new__(AppContainer)
    container._active_media_nav_search_criteria = MediaNavSearchCriteria(query="first")
    container.folder_list = MagicMock()
    container.folder_nav = MagicMock()

    container._on_media_nav_clear_search_requested()

    assert container._active_media_nav_search_criteria is None
    container.folder_nav.apply_filters.assert_called_once_with()


def test_enqueue_playlist_with_no_visible_results_uses_an_empty_list(qtbot):
    container = AppContainer.__new__(AppContainer)
    container.folder_list = MagicMock()
    container.folder_list.folder_list_view.count.return_value = 0
    container.folder_nav_filters = MagicMock()
    container.folder_nav_filters.filter_table.collect_filters.return_value = []
    container.folder_nav_filters.collect_media_filters.return_value = []
    container.folder_nav_filters.db_filter.matching_videos.return_value = [
        {"file_path": "/media/Hidden/Movie.mkv"}
    ]
    container.settings = MagicMock()
    container.settings.settings_data_model.video_player_configs = []
    container.video_player = MagicMock()
    container.log_util = MagicMock()
    _enable_query_workers(container)
    playlist_enqueued = Event()
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        playlist_enqueued.set()
    )

    container._enqueue_filtered_playlist()
    qtbot.waitUntil(playlist_enqueued.is_set)

    container.video_player.enqueue_video_paths.assert_called_once_with([])


def _make_query_container():
    container = AppContainer.__new__(AppContainer)
    _enable_query_workers(container)
    container.controller = MagicMock()
    container.controller.state.current_folder = ""
    container.folder_list = MagicMock()
    container.folder_list.folder_list_view.count.return_value = 0
    container.folder_list.media_nav_search = MagicMock()
    container.image_list = MagicMock()
    container.file_list = MagicMock()
    container.log_util = MagicMock()
    container.media_nav_search_service = MagicMock()
    container._active_media_nav_search_criteria = None
    return container


def test_media_navigation_search_runs_database_query_off_ui_thread(qtbot):
    container = _make_query_container()
    query_threads = []
    ui_threads = []
    container.folder_list.populate_view.side_effect = lambda _items: ui_threads.append(
        get_ident()
    )
    container.media_nav_search_service = MagicMock()
    container.media_nav_search_service.search.side_effect = (
        lambda _criteria, cancellation: query_threads.append(get_ident()) or []
    )
    criteria = MediaNavSearchCriteria(query="movie")

    try:
        container._on_media_nav_search_requested(criteria)
        qtbot.waitUntil(lambda: bool(query_threads and ui_threads), timeout=3000)
        assert query_threads[0] != get_ident()
        assert ui_threads == [get_ident()]
    finally:
        close_workers = getattr(container, "close_query_workers", None)
        if close_workers is not None:
            close_workers()


def test_playlist_database_query_runs_off_ui_thread(qtbot):
    container = _make_query_container()
    query_threads = []
    ui_threads = []
    container.folder_nav_filters = MagicMock()
    container.folder_nav_filters.filter_table.collect_filters.return_value = []
    container.folder_nav_filters.collect_media_filters.return_value = []

    def matching_videos(_filters, cancellation):
        query_threads.append(get_ident())
        return []

    container.folder_nav_filters.db_filter.matching_videos.side_effect = matching_videos
    container.settings = MagicMock()
    container.settings.settings_data_model.video_player_configs = []
    container.video_player = MagicMock()
    container.video_player.enqueue_video_paths.side_effect = lambda *_args: (
        ui_threads.append(get_ident())
    )

    try:
        container._enqueue_filtered_playlist()
        qtbot.waitUntil(lambda: bool(query_threads and ui_threads), timeout=3000)
        assert query_threads[0] != get_ident()
        assert ui_threads == [get_ident()]
    finally:
        close_workers = getattr(container, "close_query_workers", None)
        if close_workers is not None:
            close_workers()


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
        container._on_media_nav_search_requested(MediaNavSearchCriteria(query="old"))
        assert first_started.wait(1)
        container._on_media_nav_search_requested(MediaNavSearchCriteria(query="new"))
        qtbot.waitUntil(lambda: container.folder_list.populate_view.called)
        release_first.set()
        qtbot.waitUntil(lambda: not container._query_workers)

        container.folder_list.populate_view.assert_called_once_with([new_item])
        assert container._active_media_nav_search_criteria.query == "new"
    finally:
        release_first.set()
        container.close_query_workers()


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
        container._on_media_nav_search_requested(MediaNavSearchCriteria(query="movie"))
        assert query_started.wait(1)

        container._on_filtered_items([])

        container.folder_list.media_nav_search.show_error.assert_called_with("")
        assert container._active_media_nav_search_criteria is None
    finally:
        release_query.set()
        container.close_query_workers()


def test_stale_playlist_query_does_not_enqueue_after_newer_request(qtbot):
    container = _make_query_container()
    container.folder_list.folder_list_view.count.return_value = 1
    folder_item = MagicMock()
    folder_item.data.return_value = "/media/Movies"
    container.folder_list.folder_list_view.item.return_value = folder_item
    container.folder_nav_filters = MagicMock()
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
    container.settings = MagicMock()
    container.settings.settings_data_model.video_player_configs = []
    container.video_player = MagicMock()

    try:
        container._enqueue_filtered_playlist()
        assert first_started.wait(1)
        container._enqueue_filtered_playlist()
        qtbot.waitUntil(lambda: container.video_player.enqueue_video_paths.called)
        release_first.set()
        qtbot.waitUntil(lambda: not container._query_workers)

        container.video_player.enqueue_video_paths.assert_called_once_with(
            ["/media/Movies/New.mkv"]
        )
    finally:
        release_first.set()
        container.close_query_workers()


def test_query_worker_errors_are_reported_on_ui_thread(qtbot):
    container = _make_query_container()
    error_threads = []
    container.folder_list.media_nav_search.show_error.side_effect = lambda _message: (
        error_threads.append(get_ident())
    )
    container.media_nav_search_service.search.side_effect = RuntimeError(
        "database unavailable"
    )

    try:
        container._on_media_nav_search_requested(MediaNavSearchCriteria(query="movie"))
        qtbot.waitUntil(lambda: bool(error_threads))

        assert error_threads == [get_ident()]
        container.folder_list.media_nav_search.show_error.assert_called_once_with(
            "Search failed: database unavailable"
        )
    finally:
        container.close_query_workers()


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

    container._on_media_nav_search_requested(MediaNavSearchCriteria(query="movie"))
    assert query_started.wait(1)
    release_timer = Timer(0.05, release_query.set)
    release_timer.start()
    container.close_query_workers()
    release_timer.join()
    qtbot.wait(20)

    assert not container._query_workers
    container.folder_list.populate_view.assert_not_called()


def test_shutdown_waits_for_worker_after_grace_timeout(monkeypatch):
    query_started = Event()
    release_query = Event()
    worker = AppQueryWorker(
        "search",
        1,
        lambda _cancellation: (
            query_started.set(),
            release_query.wait(2),
            None,
        )[-1],
    )
    worker.start()
    assert query_started.wait(1)

    container = AppContainer.__new__(AppContainer)
    container._query_shutdown = False
    container._query_workers = {("search", 1): worker}
    container.log_util = MagicMock()
    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.QUERY_WORKER_SHUTDOWN_TIMEOUT_MS", 100
    )
    release_timer = Timer(0.25, release_query.set)
    release_timer.start()

    container.close_query_workers()
    release_timer.join()

    assert not worker.isRunning()
    container.log_util.error.assert_called_once()


def test_app_container_close_should_cancel_image_scans():
    container = AppContainer.__new__(AppContainer)
    container._closed = False
    container.close_scan_workers = MagicMock()
    container.close_filter_query_worker = MagicMock()
    container.close_query_workers = MagicMock()
    container.image_list = MagicMock()

    container.close()

    container.image_list.close_image_scans.assert_called_once_with()


def test_filter_sort_change_uses_folder_list_feature_api():
    container = AppContainer.__new__(AppContainer)
    select_filter_sort_mode = MagicMock()
    container.folder_list = MagicMock()
    container.folder_list.select_filter_sort_mode = select_filter_sort_mode

    container._on_filter_sort_option_changed("filter_sort")

    select_filter_sort_mode.assert_called_once_with()


def test_media_info_tag_click_replaces_search_tags_and_query():
    container = AppContainer.__new__(AppContainer)
    container.folder_nav = MagicMock()
    search_for_tag = MagicMock()
    container.folder_list = MagicMock()
    container.folder_list.search_for_tag = search_for_tag

    container._on_tag_clicked_for_filter("Drama")

    container.folder_nav.clear_saved_filter.assert_called_once_with()
    search_for_tag.assert_called_once_with(
        "Drama", replace_selected_tags=True, clear_query=True
    )


def test_settings_tag_search_adds_to_existing_search_criteria():
    container = AppContainer.__new__(AppContainer)
    search_for_tag = MagicMock()
    container.folder_list = MagicMock()
    container.folder_list.search_for_tag = search_for_tag

    container._on_tag_search_requested("Drama")

    search_for_tag.assert_called_once_with("Drama")


def test_create_filter_opens_filter_settings_through_settings_api():
    container = AppContainer.__new__(AppContainer)
    container.media_info_tabs = MagicMock()
    container.settings = MagicMock()
    filters = [{"filter": "Tag", "value": "Drama"}]

    container._on_create_filter_from_search(filters)

    container.media_info_tabs.show_settings_tab.assert_called_once_with()
    container.settings.open_add_filter.assert_called_once_with(filters)
