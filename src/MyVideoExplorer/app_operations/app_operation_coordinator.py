from __future__ import annotations

from collections.abc import Callable, Sequence
from copy import deepcopy
from typing import Any, Protocol

from PySide6.QtCore import QObject

from MyVideoExplorer.app_operations.app_operation_dispatcher import (
    AppOperationDispatcher,
)
from MyVideoExplorer.app_operations.app_operation_result import (
    PlaylistOperationResult,
    PlaylistPlayerConfig,
    SearchItemSnapshot,
    SearchOperationResult,
)
from MyVideoExplorer.app_operations.app_operation_worker import AppOperationWorker
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.media_nav_search.media_nav_search import MediaNavSearch
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    MediaNavSearchCriteria,
)
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion

OPERATION_WORKER_SHUTDOWN_TIMEOUT_MS = 2000
OPERATION_WORKER_DETACH_TIMEOUT_MS = 10000


class MatchingVideoFilter(Protocol):
    def matching_videos(
        self,
        filters: Sequence[FilterCriterion],
        sort_option: str = "default",
        cancellation: QueryCancellation | None = None,
    ) -> list[dict[str, Any]]: ...


class AppOperationCoordinator(QObject):
    """Own search and filtered-playlist request lifecycles outside the UI container."""

    def __init__(
        self,
        on_search_started: Callable[[], None],
        on_search_result: Callable[
            [MediaNavSearchCriteria, tuple[SearchItemSnapshot, ...]], None
        ],
        on_search_error: Callable[[int, str], None],
        on_playlist_result: Callable[[tuple[str, ...], PlaylistPlayerConfig], None],
        on_playlist_error: Callable[[int, str], None],
        log_error: Callable[[str], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_search_started = on_search_started
        self._on_search_result = on_search_result
        self._on_search_error = on_search_error
        self._on_playlist_result = on_playlist_result
        self._on_playlist_error = on_playlist_error
        self._log_error = log_error
        self._workers: dict[tuple[str, int], AppOperationWorker] = {}
        self._shutdown = False
        self._latest_search_request_id = 0
        self._latest_playlist_request_id = 0
        self._dispatcher = AppOperationDispatcher(
            self._on_operation_result,
            self._on_operation_error,
            self._on_operation_finished,
            self,
        )

    @property
    def active_worker_count(self) -> int:
        return len(self._workers)

    def request_search(
        self,
        criteria: MediaNavSearchCriteria,
        media_nav_search_service: MediaNavSearch,
    ) -> int | None:
        if self._shutdown:
            return None

        request_id = self.invalidate_search()
        self.invalidate_playlist()
        self._on_search_started()
        self._start_worker(
            "search",
            request_id,
            lambda cancellation: SearchOperationResult(
                criteria=criteria,
                items=tuple(
                    (
                        item.type,
                        item.name,
                        item.full_path,
                        item.depth,
                        item.file_type,
                        item.icon_name,
                        item.sort_index,
                    )
                    for item in media_nav_search_service.search(
                        criteria, cancellation=cancellation
                    )
                ),
            ),
        )
        return request_id

    def request_filtered_playlist(
        self,
        db_filter: MatchingVideoFilter,
        media_nav_search_service: MediaNavSearch,
        filters: Sequence[FilterCriterion],
        folder_order: dict[str, int],
        search_criteria: MediaNavSearchCriteria | None,
        player_config: PlaylistPlayerConfig,
    ) -> int | None:
        if self._shutdown:
            return None

        self._latest_playlist_request_id += 1
        request_id = self._latest_playlist_request_id
        self._cancel_operation_workers("playlist")
        filters_snapshot = deepcopy(filters)
        folder_order_snapshot = dict(folder_order)
        player_config_snapshot = deepcopy(player_config)
        self._start_worker(
            "playlist",
            request_id,
            lambda cancellation: PlaylistOperationResult(
                paths=tuple(
                    self._build_filtered_playlist_paths(
                        db_filter,
                        media_nav_search_service,
                        filters_snapshot,
                        folder_order_snapshot,
                        search_criteria,
                        cancellation,
                    )
                ),
                player_config=player_config_snapshot,
            ),
        )
        return request_id

    def invalidate_search(self) -> int:
        self._latest_search_request_id += 1
        self._cancel_operation_workers("search")
        return self._latest_search_request_id

    def invalidate_playlist(self) -> int:
        self._latest_playlist_request_id += 1
        self._cancel_operation_workers("playlist")
        return self._latest_playlist_request_id

    @staticmethod
    def _build_filtered_playlist_paths(
        db_filter: MatchingVideoFilter,
        media_nav_search_service: MediaNavSearch,
        filters: Sequence[FilterCriterion],
        folder_order: dict[str, int],
        search_criteria: MediaNavSearchCriteria | None,
        cancellation: QueryCancellation | None = None,
    ) -> list[str]:
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        matching_videos = db_filter.matching_videos(filters, cancellation=cancellation)
        matching_search_paths = (
            {
                FileUtils.path_identity(path)
                for path in media_nav_search_service.matching_file_paths(
                    search_criteria, cancellation=cancellation
                )
            }
            if search_criteria is not None
            else None
        )
        visible_videos: list[tuple[int, str, dict[str, Any]]] = []
        for video in matching_videos:
            if cancellation is not None:
                cancellation.raise_if_cancelled()
            video_path = FileUtils.normalize_path(str(video["file_path"]))
            parent_path = FileUtils.parent(video_path)
            matching_folder_rank = max(
                (
                    rank
                    for folder_path, rank in folder_order.items()
                    if FileUtils.is_same_or_descendant(parent_path, folder_path)
                ),
                default=None,
            )
            if matching_folder_rank is None:
                continue
            if (
                matching_search_paths is not None
                and FileUtils.path_identity(video_path) not in matching_search_paths
            ):
                continue
            visible_videos.append(
                (matching_folder_rank, FileUtils.path_identity(video_path), video)
            )
        visible_videos.sort(key=lambda item: (item[0], item[1]))
        return [video["file_path"] for _, _, video in visible_videos]

    def _start_worker(
        self,
        operation_type: str,
        request_id: int,
        operation: Callable[[QueryCancellation], object],
    ) -> None:
        if self._shutdown:
            return
        worker = AppOperationWorker(operation_type, request_id, operation, parent=self)
        key = (operation_type, request_id)
        self._workers[key] = worker
        worker.completed.connect(self._dispatcher.dispatch_result)
        worker.failed.connect(self._dispatcher.dispatch_error)
        worker.finished.connect(self._dispatcher.dispatch_finished)
        worker.start()

    def _cancel_operation_workers(self, operation_type: str) -> None:
        for (active_type, request_id), worker in tuple(self._workers.items()):
            if active_type != operation_type:
                continue
            if worker.isRunning():
                try:
                    worker.cancel()
                except Exception as error:  # noqa: BLE001 - quit-path error collection
                    try:
                        self._log_error(
                            f"Failed to interrupt {operation_type} operation worker: "
                            f"{error}"
                        )
                    except Exception:  # noqa: BLE001 - logging must not raise
                        pass
            else:
                # Finished workers whose `finished` dispatch has not landed yet;
                # drop the reference so cancelled slots cannot accumulate zombies.
                self._workers.pop((active_type, request_id), None)
                worker.deleteLater()

    def _on_operation_result(
        self, operation_type: str, request_id: int, result: object
    ) -> None:
        if self._shutdown:
            return
        if operation_type == "search":
            if request_id != self._latest_search_request_id:
                return
            if not isinstance(result, SearchOperationResult):
                self._on_search_error(request_id, "Invalid search result payload.")
                return
            self._on_search_result(result.criteria, result.items)
        elif (
            operation_type == "playlist"
            and request_id == self._latest_playlist_request_id
        ):
            if not isinstance(result, PlaylistOperationResult):
                self._on_playlist_error(request_id, "Invalid playlist result payload.")
                return
            self._on_playlist_result(result.paths, result.player_config)

    def _on_operation_error(
        self, operation_type: str, request_id: int, error: str
    ) -> None:
        if self._shutdown:
            return
        if operation_type == "search":
            if request_id == self._latest_search_request_id:
                self._on_search_error(request_id, error)
        elif (
            operation_type == "playlist"
            and request_id == self._latest_playlist_request_id
        ):
            self._on_playlist_error(request_id, error)

    def _on_operation_finished(self, worker: AppOperationWorker) -> None:
        self._workers.pop((worker.operation_type, worker.request_id), None)
        worker.deleteLater()

    def shutdown(self) -> None:
        if self._shutdown:
            return
        self._shutdown = True
        workers = tuple(self._workers.values())
        errors: list[Exception] = []
        for worker in workers:
            try:
                worker.cancel()
            except Exception as error:  # noqa: BLE001 - quit-path error collection
                errors.append(error)
                self._log_shutdown_error(
                    f"Failed to interrupt operation worker: {error}", errors
                )
        for worker in workers:
            try:
                if not worker.wait(OPERATION_WORKER_SHUTDOWN_TIMEOUT_MS):
                    self._log_shutdown_error(
                        "Operation worker exceeded shutdown grace period; "
                        "waiting briefly for safe thread completion before detaching",
                        errors,
                    )
                    if not worker.wait(OPERATION_WORKER_DETACH_TIMEOUT_MS):
                        self._log_shutdown_error(
                            "Operation worker still running after detach timeout; "
                            "detaching without confirmation (unsafe shutdown)",
                            errors,
                        )
            except Exception as error:  # noqa: BLE001 - quit-path error collection
                errors.append(error)
        remaining_workers = {
            key: worker for key, worker in self._workers.items() if worker.isRunning()
        }
        self._workers.clear()
        self._workers.update(remaining_workers)
        if errors:
            raise ExceptionGroup("Failed to close operation workers", errors)

    def _log_shutdown_error(self, message: str, errors: list[Exception]) -> None:
        try:
            self._log_error(message)
        except Exception as error:  # noqa: BLE001 - shutdown logging must not raise
            errors.append(error)
