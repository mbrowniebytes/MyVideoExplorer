from __future__ import annotations

import time
from threading import Event, Timer
from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.app_operations.app_operation_coordinator import (
    AppOperationCoordinator,
)
from MyVideoExplorer.app_operations.results.search_operation_result import (
    SearchOperationResult,
)
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    MediaNavSearchCriteria,
)


@pytest.fixture
def operation_coordinator():
    callbacks = MagicMock()
    coordinator = AppOperationCoordinator(
        on_search_started=callbacks.on_search_started,
        on_search_result=callbacks.on_search_result,
        on_search_error=callbacks.on_search_error,
        on_playlist_result=callbacks.on_playlist_result,
        on_playlist_error=callbacks.on_playlist_error,
        log_error=callbacks.log_error,
    )
    yield coordinator, callbacks
    for worker in tuple(coordinator._workers.values()):
        worker.cancel()
        worker.wait()
    coordinator.shutdown()


def test_search_requests_should_cancel_superseded_work_and_reject_stale_results(
    qtbot, operation_coordinator
):
    coordinator, callbacks = operation_coordinator
    first_started = Event()
    release_first = Event()
    first_cancellations = []

    def search(criteria, cancellation):
        if criteria.query == "old":
            first_started.set()
            first_cancellations.append(cancellation)
            release_first.wait(2)
        return []

    search_service = MagicMock()
    search_service.search.side_effect = search
    first_criteria = MediaNavSearchCriteria(query="old")
    latest_criteria = MediaNavSearchCriteria(query="latest")

    first_request_id = coordinator.request_search(first_criteria, search_service)
    assert first_started.wait(1)
    latest_request_id = coordinator.request_search(latest_criteria, search_service)

    assert first_request_id == 1
    assert latest_request_id == 2
    assert first_cancellations[0].cancelled
    qtbot.waitUntil(lambda: callbacks.on_search_result.call_count == 1)
    coordinator._on_operation_result(
        "search",
        first_request_id,
        SearchOperationResult(
            criteria=first_criteria,
            items=(("dir", "old", "/old", 1, None, None, None),),
        ),
    )
    release_first.set()
    qtbot.waitUntil(lambda: coordinator.active_worker_count == 0)

    callbacks.on_search_result.assert_called_once_with(latest_criteria, ())
    callbacks.on_search_error.assert_not_called()
    assert callbacks.on_search_started.call_count == 2


def test_playlist_request_should_return_sorted_visible_paths(
    qtbot, operation_coordinator
):
    coordinator, callbacks = operation_coordinator
    db_filter = MagicMock()
    db_filter.matching_videos.return_value = [
        {"file_path": "/media/B/Zulu.mkv"},
        {"file_path": "/media/A/Beta.mkv"},
        {"file_path": "/media/A/Alpha.mkv"},
        {"file_path": "/media/Hidden/Hidden.mkv"},
    ]
    search_service = MagicMock()
    player_config = ("player", "player.exe", "--play")

    request_id = coordinator.request_filtered_playlist(
        db_filter=db_filter,
        media_nav_search_service=search_service,
        filters=[],
        folder_order={"/media/A": 0, "/media/B": 1},
        search_criteria=None,
        player_config=player_config,
    )
    qtbot.waitUntil(lambda: callbacks.on_playlist_result.call_count == 1)
    qtbot.waitUntil(lambda: coordinator.active_worker_count == 0)

    assert request_id == 1
    callbacks.on_playlist_result.assert_called_once_with(
        ("/media/A/Alpha.mkv", "/media/A/Beta.mkv", "/media/B/Zulu.mkv"),
        player_config,
    )
    callbacks.on_playlist_error.assert_not_called()


def test_search_and_playlist_failures_should_dispatch_errors(
    qtbot, operation_coordinator
):
    coordinator, callbacks = operation_coordinator
    search_service = MagicMock()
    search_service.search.side_effect = RuntimeError("search failed")
    criteria = MediaNavSearchCriteria(query="movie")
    search_request_id = coordinator.request_search(criteria, search_service)
    qtbot.waitUntil(lambda: callbacks.on_search_error.call_count == 1)

    db_filter = MagicMock()
    db_filter.matching_videos.side_effect = RuntimeError("playlist failed")
    playlist_request_id = coordinator.request_filtered_playlist(
        db_filter=db_filter,
        media_nav_search_service=search_service,
        filters=[],
        folder_order={},
        search_criteria=None,
        player_config=None,
    )
    qtbot.waitUntil(lambda: callbacks.on_playlist_error.call_count == 1)
    qtbot.waitUntil(lambda: coordinator.active_worker_count == 0)

    callbacks.on_search_error.assert_called_once_with(
        search_request_id, "search failed"
    )
    callbacks.on_playlist_error.assert_called_once_with(
        playlist_request_id, "playlist failed"
    )
    callbacks.on_search_result.assert_not_called()
    callbacks.on_playlist_result.assert_not_called()
    assert callbacks.log_error.call_count == 2
    search_diagnostic = callbacks.log_error.call_args_list[0].args[0]
    playlist_diagnostic = callbacks.log_error.call_args_list[1].args[0]
    assert "RuntimeError" in search_diagnostic
    assert "search failed" in search_diagnostic
    assert "RuntimeError" in playlist_diagnostic
    assert "playlist failed" in playlist_diagnostic


def test_invalidate_search_should_cancel_worker_and_suppress_completion(
    qtbot, operation_coordinator
):
    coordinator, callbacks = operation_coordinator
    query_started = Event()
    release_query = Event()
    cancellation_state = []

    def search(_criteria, cancellation):
        cancellation_state.append(cancellation)
        query_started.set()
        release_query.wait(2)
        return []

    search_service = MagicMock()
    search_service.search.side_effect = search
    criteria = MediaNavSearchCriteria(query="movie")
    request_id = coordinator.request_search(criteria, search_service)
    assert query_started.wait(1)

    next_request_id = coordinator.invalidate_search()
    release_query.set()
    qtbot.waitUntil(lambda: coordinator.active_worker_count == 0)

    assert next_request_id == request_id + 1
    assert cancellation_state[0].cancelled
    callbacks.on_search_result.assert_not_called()
    callbacks.on_search_error.assert_not_called()


def test_cancel_should_prune_finished_workers_and_not_accumulate_zombies(
    qtbot, operation_coordinator
):
    coordinator, callbacks = operation_coordinator
    search_service = MagicMock()
    search_service.search.return_value = []
    criteria = MediaNavSearchCriteria(query="quick")

    coordinator.request_search(criteria, search_service)
    qtbot.waitUntil(lambda: coordinator.active_worker_count == 0)
    assert coordinator.active_worker_count == 0

    # Worker already finished but not yet popped via `finished`: cancel path
    # must prune the stale reference instead of leaving a zombie entry.
    stale_worker = coordinator._workers.get(("search", 1))
    if stale_worker is None:
        stale_worker = MagicMock()
        stale_worker.isRunning.return_value = False
        coordinator._workers[("search", 1)] = stale_worker

    coordinator._cancel_operation_workers("search")

    assert coordinator.active_worker_count == 0
    stale_worker.deleteLater.assert_called_once()
    callbacks.on_search_error.assert_not_called()


def test_shutdown_should_cancel_workers_and_ignore_late_results(
    qtbot, operation_coordinator
):
    coordinator, callbacks = operation_coordinator
    query_started = Event()
    release_query = Event()
    search_service = MagicMock()
    search_service.search.side_effect = lambda _criteria, cancellation: (
        query_started.set(),
        release_query.wait(2),
        [],
    )[-1]
    criteria = MediaNavSearchCriteria(query="movie")

    coordinator.request_search(criteria, search_service)
    assert query_started.wait(1)
    release_timer = Timer(0.05, release_query.set)
    release_timer.start()
    coordinator.shutdown()
    release_timer.join()

    assert coordinator.active_worker_count == 0
    assert coordinator.request_search(criteria, search_service) is None
    callbacks.on_search_result.assert_not_called()
    callbacks.on_search_error.assert_not_called()
    callbacks.on_search_started.assert_called_once_with()


def test_shutdown_should_wait_for_workers_before_coordinator_destruction(
    qtbot, monkeypatch
):
    callbacks = MagicMock()
    coordinator = AppOperationCoordinator(
        on_search_started=callbacks.on_search_started,
        on_search_result=callbacks.on_search_result,
        on_search_error=callbacks.on_search_error,
        on_playlist_result=callbacks.on_playlist_result,
        on_playlist_error=callbacks.on_playlist_error,
        log_error=callbacks.log_error,
    )
    query_started = Event()
    release_query = Event()

    def search(_criteria, cancellation):
        query_started.set()
        release_query.wait(2.0)
        return []

    search_service = MagicMock()
    search_service.search.side_effect = search
    criteria = MediaNavSearchCriteria(query="stuck")

    coordinator.request_search(criteria, search_service)
    assert query_started.wait(1)
    worker = coordinator._workers[("search", 1)]
    worker_destroyed = Event()
    worker.destroyed.connect(worker_destroyed.set)

    # Cap the initial grace period and prove shutdown keeps ownership until done.
    monkeypatch.setattr(
        "MyVideoExplorer.app_operations.app_operation_coordinator."
        "OPERATION_WORKER_SHUTDOWN_TIMEOUT_MS",
        50,
    )

    release_timer = Timer(0.25, release_query.set)
    release_timer.start()
    started = time.monotonic()
    coordinator.shutdown()
    elapsed_ms = (time.monotonic() - started) * 1000
    release_timer.join()

    assert elapsed_ms >= 150
    assert not worker.isRunning()
    assert worker.parent() is coordinator
    assert coordinator.request_search(criteria, search_service) is None

    coordinator_destroyed = Event()
    coordinator.destroyed.connect(coordinator_destroyed.set)
    coordinator.deleteLater()
    qtbot.waitUntil(coordinator_destroyed.is_set)
    qtbot.waitUntil(worker_destroyed.is_set)
    callbacks.on_search_result.assert_not_called()
    assert callbacks.log_error.call_count >= 1
