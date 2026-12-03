from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from copy import deepcopy
from typing import Any, cast

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMainWindow

from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app.app_query_dispatcher import AppQueryDispatcher
from MyVideoExplorer.app.app_query_worker import AppQueryWorker
from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_filter.folder_filter_filter import FolderFilterFilter
from MyVideoExplorer.folder_list.folder_list import FolderList
from MyVideoExplorer.folder_list.media_nav_search import (
    MediaNavSearch,
    MediaNavSearchCriteria,
)
from MyVideoExplorer.folder_nav.folder_nav import FolderNav
from MyVideoExplorer.image_list.image_list import ImageList
from MyVideoExplorer.image_list.image_list_view import ImageListView
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info import MediaInfo
from MyVideoExplorer.media_info.media_info_view import MediaInfoView
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.media_info_tabs.media_info_tabs import MediaInfoTabs
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.settings.settings_state import DEFAULTS_APP_FILE, SETTINGS_APP_FILE
from MyVideoExplorer.utils.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.file_util_model import FileUtilModel, FileUtilModelType
from MyVideoExplorer.utils.filter_criteria_value import FilterCriterion
from MyVideoExplorer.utils.font_util import FontUtil
from MyVideoExplorer.utils.json_util import JsonUtil
from MyVideoExplorer.utils.log_util import LogUtil
from MyVideoExplorer.utils.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.str_util import StrUtil
from MyVideoExplorer.video_player.video_player import VideoPlayer

DEFAULT_WINDOW_SIZE = (1200, 700)
MIN_WINDOW_SIZE = (1000, 500)
QUERY_WORKER_SHUTDOWN_TIMEOUT_MS = 2000
SearchItemSnapshot = tuple[
    FileUtilModelType, str, str, int, str | None, str | None, int | None
]
PlaylistPlayerConfig = tuple[str, str, str] | None


class AppContainer:
    """
    Composition root: instantiates all components and wires signals.
    Separates CONSTRUCTION from LAYOUT (which stays in App.build()).
    """

    def __init__(self, window: QMainWindow) -> None:
        self._closed = False
        try:
            self._initialize(window)
        except Exception as error:
            try:
                self.close()
            except Exception as cleanup_error:
                error.add_note(
                    f"Cleanup after container initialization failed: {cleanup_error}"
                )
            log_util = getattr(self, "log_util", None)
            if log_util is not None:
                try:
                    log_util.close()
                except Exception as cleanup_error:
                    error.add_note(
                        f"Closing startup logger after initialization failed: {cleanup_error}"
                    )
            raise

    def _initialize(self, window: QMainWindow) -> None:
        self.window = window
        # Load saved log level using the shared startup logger instance.
        log_util = LogUtil.get_default().configure("error")
        self.log_util = log_util  # Set early so available even if initialization fails

        try:
            json_util = JsonUtil(log_util)
            if not SETTINGS_APP_FILE.exists() and DEFAULTS_APP_FILE.exists():
                try:
                    SETTINGS_APP_FILE.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(DEFAULTS_APP_FILE, SETTINGS_APP_FILE)
                except OSError as e:
                    self.log_util.error(
                        f"Failed to create {SETTINGS_APP_FILE} from {DEFAULTS_APP_FILE}: {e}"
                    )
            app_data = json_util.load_json(DEFAULTS_APP_FILE)
            if SETTINGS_APP_FILE.exists():
                app_data.update(json_util.load_json(SETTINGS_APP_FILE))
            log_level = app_data.get("log_level", "error")

            self.log_util = log_util.configure(log_level)
            self.log_util.log_memory("Application starting...")
        except Exception as e:
            self.log_util.error(f"Error loading configuration: {e}")
            raise

        try:
            self.path_utils = FileUtils()
            self.file_util = FileUtil(self.log_util, self.path_utils)
            self.lang = LangEn()
            self.settings = Settings(self.log_util, self.file_util, self.lang)
        except Exception as e:
            self.log_util.error(f"Error initializing Settings: {e}")
            raise

        try:
            self.json_util = JsonUtil(self.log_util)
            self.nfo_parse_util = NfoParseUtil(self.file_util, self.log_util)
            self.str_util = StrUtil(self.log_util)
            self.font_util = FontUtil(self.log_util, self.file_util)
            self.db_play_history = DbPlayHistory(
                self.settings.settings_data_model, self.path_utils
            )
            self.db_tags = DbTags(
                self.settings.settings_data_model, path_utils=self.path_utils
            )
            self.settings.tag_store = self.db_tags

            self.signals = SignalRegistry()
            self.controller = AppController(self.log_util, self.signals)

            self.folder_nav_filters_filter = FolderFilterFilter(
                self.nfo_parse_util,
                self.settings.settings_data_model,
                self.log_util,
                self.path_utils,
            )
            self.media_nav_search_service = MediaNavSearch(
                self.settings.settings_data_model, self.path_utils
            )
            self._active_media_nav_search_criteria: MediaNavSearchCriteria | None = None
            self._query_dispatcher = AppQueryDispatcher(self, self.window)
            self._query_workers: dict[tuple[str, int], AppQueryWorker] = {}
            self._query_shutdown = False
            self._latest_search_request_id = 0
            self._latest_playlist_request_id = 0
            self.folder_list = FolderList(
                self.file_util, self.settings, self.log_util, self.lang
            )
            self.folder_list.setParent(self.window)

            self.folder_nav_filters = FolderFilters(
                self.folder_nav_filters_filter,
                self.file_util,
                self.settings,
                self.log_util,
                self.lang,
            )
            self.folder_nav_filters.setParent(self.window)
            self.folder_nav = FolderNav(self.folder_nav_filters, self.log_util)
            self.folder_nav.setParent(self.window)
            self.file_list = FileList(self.file_util, self.log_util, self.lang)
            self.file_list.setParent(self.window)

            self.media_info_view = MediaInfoView(
                self.nfo_parse_util, self.str_util, self.log_util, self.lang
            )
            self.media_info_view.setParent(self.window)
            self.media_info_side_view = MediaInfoSideView(
                self.nfo_parse_util,
                self.str_util,
                self.log_util,
                self.db_play_history,
                self.db_tags,
                self.settings.settings_data_model,
                lang=self.lang,
            )
            self.media_info_side_view.setParent(self.window)
            self.media_info = MediaInfo(
                self.media_info_view, self.media_info_side_view, self.log_util
            )
            self.media_info.setParent(self.window)

            self.image_list_view = ImageListView(
                self.str_util,
                self.media_info_side_view,
                self.file_list,
                self.log_util,
                self.lang,
            )
            self.image_list_view.setParent(self.window)
            self.image_list = ImageList(
                self.file_util,
                self.settings,
                self.nfo_parse_util,
                self.str_util,
                self.image_list_view,
                self.file_list,
                self.log_util,
                self.lang,
            )
            self.image_list.setParent(self.window)

            self.video_player = VideoPlayer(self.file_util, self.log_util)

            self.media_info_tabs = MediaInfoTabs(
                self.log_util,
                media_info=self.media_info,
                image_list=self.image_list,
                settings=self.settings,
                lang=self.lang,
            )
            self.media_info_tabs.setParent(self.window)

            self._wire_all_signals()
            application = QCoreApplication.instance()
            if application is not None:
                application.aboutToQuit.connect(self.close_query_workers)
                application.aboutToQuit.connect(self.close_scan_workers)
                application.aboutToQuit.connect(self.video_player.shutdown)

            # Apply saved launch size and position immediately so the app opens
            # using the user's preferred settings (if present).
            try:
                self.resize_window(
                    self.window,
                    app_size=self.settings.settings_data_model.launch_app_size,
                    app_pos=self.settings.settings_data_model.launch_app_pos,
                    apply_resize=True,
                )
            except Exception as e:
                self.log_util.debug(f"Failed applying initial window size/pos: {e}")
        except Exception as e:
            self.log_util.error(
                f"Error during component initialization: {e}",
                extra_info={"component_error": str(e)},
            )
            raise

    def _wire_all_signals(self) -> None:
        """
        Single place where all signal connections happen.
        No dynamic event-handler assignment belongs here.
        """
        self._wire_user_inputs()
        self._wire_controller_outputs()
        self._wire_component_interactions()

    @staticmethod
    def _connect(signal: Any, slot: Callable[..., None]) -> None:
        signal.connect(slot)

    def _wire_user_inputs(self) -> None:
        """User interactions → Controller state."""
        self._connect(
            self.folder_nav.root_folder_changed,
            lambda p: self.controller.set_root_folders(p.data),
        )
        self._connect(
            self.folder_nav.selected_folder_changed,
            lambda p: self.controller.set_current_folder(p.data),
        )
        self._connect(
            self.folder_list.folder_selected_intent,
            lambda p: self.controller.set_current_folder(p.data),
        )
        self._connect(
            self.folder_list.folder_navigation_requested,
            lambda p: self.controller.set_current_folder(p.data),
        )
        self._connect(
            self.file_list.file_selected_intent,
            lambda payload: self.controller.set_current_file(payload.data),
        )
        self._connect(
            self.image_list.image_selected_intent,
            lambda p: self.controller.set_current_file(p.data),
        )
        self._connect(
            self.media_info_tabs.tab_selection_changed, self.controller.set_current_tab
        )
        self._connect(
            self.settings.media_settings_tab.changed,
            lambda p: self.folder_list.refresh_icons(),
        )
        self._connect(
            self.settings.media_settings_tab.root_folders_changed,
            lambda p: self.controller.set_root_folders(p.data),
        )
        self._connect(
            self.folder_nav_filters.loading_started, self.folder_list.show_loading_state
        )

    def _wire_controller_outputs(self) -> None:
        """Controller state changes → Component refreshes."""
        self._connect(
            self.signals.root_folders_changed,
            lambda p: self.folder_nav.set_root_folders(p.data),
        )
        self._connect(
            self.signals.selected_folder_changed,
            lambda p: self._on_folder_selected(p.data),
        )
        self._connect(
            self.signals.file_changed,
            lambda p: self._on_file_changed(p.data),
        )
        self._connect(
            self.signals.image_changed,
            lambda p: self.image_list.set_selected_image(p.data),
        )
        self._connect(self.signals.tab_changed, lambda p: self._on_tab_changed(p.data))
        self._connect(
            self.settings.settings_data_model.settings_changed,
            lambda p: self.folder_list.refresh_icons(),
        )
        self._connect(
            self.settings.settings_data_model.window_size_changed,
            lambda p: self.resize_window(self.window, p.data),
        )
        self._connect(
            self.settings.settings_data_model.window_pos_changed,
            lambda p: self.resize_window(
                self.window, app_pos=p.data, apply_resize=False
            ),
        )

    def _wire_component_interactions(self) -> None:
        """Component-to-component interactions (local, not via controller)."""
        self._connect(
            self.image_list.wheel_step,
            lambda p: self.folder_list.select_next_folder(p.data),
        )
        self._connect(
            self.image_list.context_menu_requested,
            lambda p: self.image_list.request_next_image(),
        )
        self._connect(
            self.image_list.double_click_requested,
            lambda p: self._play_video_with_default_player(),
        )
        self._connect(
            self.image_list_view.play_video_requested,
            lambda p: self._play_video_from_current_folder(),
        )
        self._connect(
            self.video_player.video_launch_started, self._record_video_launch_started
        )
        self._connect(
            self.media_info.play_video_requested,
            lambda p: self._play_video_from_current_folder(),
        )
        title_widget = self.image_list_view.title_widget
        title_widget.set_video_players(
            self.settings.settings_data_model.video_player_configs
        )
        self._connect(
            title_widget.video_player_requested,
            self._play_video_with_configured_player,
        )
        self._connect(
            self.settings.player_settings_tab.player_configurations_changed,
            lambda p: title_widget.set_video_players(p),
        )
        self._connect(
            self.folder_nav.filtered_items_updated,
            lambda p: self._on_filtered_items(p.data),
        )
        self._connect(self.folder_nav.filter_failed, self.folder_list.show_scan_error)
        self._connect(
            self.folder_list.clear_filter_requested, self.folder_nav.clear_saved_filter
        )
        self._connect(
            self.folder_list.folder_sort_changed,
            self.folder_nav_filters.set_folder_sort_option,
        )
        self._connect(
            self.folder_nav_filters.filter_sort_label_changed,
            self.folder_list.set_filter_sort_label,
        )
        self._connect(
            self.folder_nav_filters.filter_sort_option_changed,
            self._on_filter_sort_option_changed,
        )
        self._connect(
            self.folder_nav_filters.saved_filter_selection_changed,
            self.folder_list.set_clear_filter_enabled,
        )
        self._connect(
            self.folder_list.media_nav_search_requested,
            self._on_media_nav_search_requested,
        )
        self._connect(
            self.folder_list.media_nav_clear_search_requested,
            self._on_media_nav_clear_search_requested,
        )
        self._connect(
            self.media_info_side_view.tag_clicked,
            self._on_tag_clicked_for_filter,
        )
        self._connect(
            self.settings.tags_settings_tab.tag_cloud_settings.tag_search_requested,
            self._on_tag_search_requested,
        )
        self._connect(
            self.folder_list.media_nav_search.create_filter_requested,
            self._on_create_filter_from_search,
        )
        self._connect(
            self.folder_list.enqueue_playlist_requested,
            self._enqueue_filtered_playlist,
        )
        self._connect(
            self.folder_nav.enqueue_playlist_requested,
            self._enqueue_filtered_playlist,
        )

    def _on_filter_sort_option_changed(self, sort_option: str) -> None:
        """When a filter is selected, auto-set the folder sort to use the filter's sort setting."""
        self.folder_list.select_filter_sort_mode()

    def _on_tag_clicked_for_filter(self, tag: str) -> None:
        """Handle tag click from media info panel: clear search, add tag, and submit search."""
        self.folder_nav.clear_saved_filter()
        self.folder_list.search_for_tag(
            tag, replace_selected_tags=True, clear_query=True
        )

    def _on_tag_search_requested(self, tag: str) -> None:
        """Handle search button click from Settings Tags: add tag to search criteria and refresh."""
        self.folder_list.search_for_tag(tag)

    def _on_create_filter_from_search(self, filters: list[dict[str, str]]) -> None:
        """Handle Create Filter from Search by opening the filter editor."""
        self.media_info_tabs.show_settings_tab()
        self.settings.open_add_filter(filters)

    def _on_media_nav_search_requested(self, criteria: MediaNavSearchCriteria) -> None:
        self._latest_search_request_id += 1
        request_id = self._latest_search_request_id
        self._cancel_query_workers("search")
        self._invalidate_playlist_queries()
        self.folder_list.media_nav_search.show_searching()
        self._start_query_worker(
            "search",
            request_id,
            lambda cancellation: (
                criteria,
                tuple(
                    (
                        item.type,
                        item.name,
                        item.full_path,
                        item.depth,
                        item.file_type,
                        item.icon_name,
                        item.sort_index,
                    )
                    for item in self.media_nav_search_service.search(
                        criteria, cancellation=cancellation
                    )
                ),
            ),
        )

    def _on_media_nav_clear_search_requested(self) -> None:
        self._invalidate_search_queries()
        self._invalidate_playlist_queries()
        self._active_media_nav_search_criteria = None
        self.folder_list.media_nav_search.show_error("")
        self.folder_nav.apply_filters()

    def _on_tab_changed(self, tab_id: MediaInfoTab) -> None:
        """Bridge: translate controller signal to component method."""
        self.media_info.refresh(self.controller.state.current_folder, tab_id)

    def _play_video_from_current_folder(self) -> None:
        folder_path = self.controller.state.current_folder
        if not folder_path:
            return
        self.video_player.play_folder_with_external_app(folder_path)

    def _play_video_with_default_player(self) -> None:
        config = next(
            (
                player
                for player in self.settings.settings_data_model.video_player_configs
                if player["is_default"]
            ),
            None,
        )
        if config is None or config["id"] == "os_default":
            self._play_video_from_current_folder()
            return
        self._play_video_with_configured_player(config["id"])

    def _enqueue_filtered_playlist(self) -> None:
        """Enqueue videos from every folder in the navigation list."""
        config = next(
            (
                player
                for player in self.settings.settings_data_model.video_player_configs
                if player["is_default"]
            ),
            None,
        )
        filters = self.folder_nav_filters.filter_table.collect_filters()
        filters.extend(self.folder_nav_filters.collect_media_filters())
        filters = deepcopy(filters)
        folder_order: dict[str, int] = {}
        for row in range(self.folder_list.folder_list_view.count()):
            item = self.folder_list.folder_list_view.item(row)
            folder_path = item.data(Qt.ItemDataRole.UserRole)
            if folder_path:
                folder_order[FileUtils.path_identity(folder_path)] = row

        search_criteria = getattr(self, "_active_media_nav_search_criteria", None)
        config = deepcopy(config) if config is not None else None
        player_config = (
            (
                str(config["id"]),
                str(config.get("executable", "")),
                str(config.get("arguments", "")),
            )
            if config is not None
            else None
        )
        self._latest_playlist_request_id += 1
        request_id = self._latest_playlist_request_id
        self._cancel_query_workers("playlist")
        self._start_query_worker(
            "playlist",
            request_id,
            lambda cancellation: (
                tuple(
                    self._build_filtered_playlist_paths(
                        self.folder_nav_filters.db_filter,
                        self.media_nav_search_service,
                        filters,
                        folder_order,
                        search_criteria,
                        cancellation,
                    )
                ),
                player_config,
            ),
        )

    @staticmethod
    def _build_filtered_playlist_paths(
        db_filter: Any,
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

    def _start_query_worker(
        self,
        query_type: str,
        request_id: int,
        operation: Callable[[QueryCancellation], object],
    ) -> None:
        if self._query_shutdown:
            return
        worker = AppQueryWorker(query_type, request_id, operation, parent=self.window)
        key = (query_type, request_id)
        self._query_workers[key] = worker
        worker.completed.connect(self._query_dispatcher.dispatch_result)
        worker.failed.connect(self._query_dispatcher.dispatch_error)
        worker.finished.connect(self._query_dispatcher.dispatch_finished)
        worker.start()

    def _cancel_query_workers(self, query_type: str) -> None:
        for (active_type, _), worker in tuple(
            getattr(self, "_query_workers", {}).items()
        ):
            if active_type == query_type and worker.isRunning():
                try:
                    worker.cancel()
                except Exception as error:
                    log_util = getattr(self, "log_util", None)
                    if log_util is not None:
                        log_util.error(
                            f"Failed to interrupt {query_type} query worker: {error}"
                        )

    def _invalidate_search_queries(self) -> None:
        self._latest_search_request_id = (
            getattr(self, "_latest_search_request_id", 0) + 1
        )
        self._cancel_query_workers("search")

    def _invalidate_playlist_queries(self) -> None:
        self._latest_playlist_request_id = (
            getattr(self, "_latest_playlist_request_id", 0) + 1
        )
        self._cancel_query_workers("playlist")

    def _on_query_worker_result(
        self, query_type: str, request_id: int, result: Any
    ) -> None:
        if self._query_shutdown:
            return
        if query_type == "search":
            if request_id != self._latest_search_request_id:
                return
            criteria, item_snapshots = cast(
                tuple[MediaNavSearchCriteria, tuple[SearchItemSnapshot, ...]], result
            )
            items = [FileUtilModel(*item) for item in item_snapshots]
            self.folder_list.media_nav_search.show_error("")
            self._on_filtered_items(items, search_criteria=criteria)
        elif query_type == "playlist":
            if request_id != self._latest_playlist_request_id:
                return
            video_paths, config = cast(
                tuple[tuple[str, ...], PlaylistPlayerConfig], result
            )
            video_paths = list(video_paths)
            self.log_util.info(
                f"Enqueue filtered playlist: {len(video_paths)} filtered videos"
            )
            if config is None or config[0] == "os_default":
                self.video_player.enqueue_video_paths(video_paths)
            else:
                self.video_player.enqueue_video_paths(
                    video_paths,
                    config[1],
                    config[2],
                )

    def _on_query_worker_error(
        self, query_type: str, request_id: int, error: str
    ) -> None:
        if self._query_shutdown:
            return
        if query_type == "search":
            if request_id != self._latest_search_request_id:
                return
            self.log_util.error(
                f"Media navigation search failed: {error}",
                extra_info={"request_id": request_id},
            )
            self.folder_list.media_nav_search.show_error(f"Search failed: {error}")
        elif query_type == "playlist":
            if request_id == self._latest_playlist_request_id:
                self.log_util.error(f"Filtered playlist query failed: {error}")

    def _on_query_worker_finished(self, worker: AppQueryWorker) -> None:
        self._query_workers.pop((worker.query_type, worker.request_id), None)
        worker.deleteLater()

    def close_query_workers(self) -> None:
        if getattr(self, "_query_shutdown", False):
            return
        self._query_shutdown = True
        query_workers = getattr(self, "_query_workers", {})
        workers = tuple(query_workers.values())
        errors: list[Exception] = []
        for worker in workers:
            try:
                worker.cancel()
            except Exception as error:
                errors.append(error)
                log_util = getattr(self, "log_util", None)
                if log_util is not None:
                    try:
                        log_util.error(f"Failed to interrupt query worker: {error}")
                    except Exception as log_error:
                        errors.append(log_error)
        for worker in workers:
            try:
                if not worker.wait(QUERY_WORKER_SHUTDOWN_TIMEOUT_MS):
                    log_util = getattr(self, "log_util", None)
                    if log_util is not None:
                        try:
                            log_util.error(
                                "Query worker exceeded shutdown grace period; "
                                "waiting for safe thread completion"
                            )
                        except Exception as log_error:
                            errors.append(log_error)
                    worker.wait()
            except Exception as error:
                errors.append(error)
        if query_workers is not None:
            remaining_workers = {
                key: worker
                for key, worker in query_workers.items()
                if worker.isRunning()
            }
            query_workers.clear()
            query_workers.update(remaining_workers)
        if errors:
            raise ExceptionGroup("Failed to close query workers", errors)

    def close_scan_workers(self) -> None:
        """Stop background filesystem scans before releasing the UI."""
        file_util = getattr(self, "file_util", None)
        if file_util is not None:
            file_util.close()

    def close(self) -> None:
        """Close resources created by the container once, including partial setup."""
        if self._closed:
            return
        self._closed = True
        errors: list[Exception] = []
        close_actions = [
            self.close_scan_workers,
            self.close_filter_query_worker,
            self.close_query_workers,
        ]
        image_list = getattr(self, "image_list", None)
        if image_list is not None:
            close_actions.append(image_list.close_image_scans)
        video_player = getattr(self, "video_player", None)
        if video_player is not None:
            close_actions.append(video_player.shutdown)

        for close_action in close_actions:
            try:
                close_action()
            except Exception as error:
                errors.append(error)
        if errors:
            raise ExceptionGroup("Failed to close app container resources", errors)

    def close_filter_query_worker(self) -> None:
        """Stop an active folder-filter query before releasing the application UI."""
        filters = getattr(self, "folder_nav_filters", None)
        if filters is not None:
            filters.cancel_active_filter_query()

    def _play_video_with_configured_player(self, player_id: str) -> None:
        if player_id == "os_default":
            self._play_video_from_current_folder()
            return

        folder_path = self.controller.state.current_folder
        if not folder_path:
            return

        config = next(
            (
                player
                for player in self.settings.settings_data_model.video_player_configs
                if player["id"] == player_id
            ),
            None,
        )
        if config is None or not config["executable"]:
            self.log_util.warning(
                f"No executable configured for video player '{player_id}'."
            )
            return

        self.video_player.play_folder_with_player(
            config["executable"],
            folder_path,
            config.get("arguments", ""),
        )

    def _record_video_launch_started(self, file_path: str) -> None:
        """Record that the OS created a player process; playback itself is unobservable."""
        if not self.db_play_history.record_playback(file_path):
            self.log_util.warning(f"Could not record playback for {file_path}")
            return
        if self.media_info_side_view.media_file_path == file_path:
            self.media_info_side_view.refresh_play_history()

    def _on_filtered_items(
        self,
        items: list[FileUtilModel],
        *,
        search_criteria: MediaNavSearchCriteria | None = None,
    ) -> None:
        self._invalidate_playlist_queries()
        if search_criteria is None:
            self._invalidate_search_queries()
            self.folder_list.media_nav_search.show_error("")
        self._active_media_nav_search_criteria = search_criteria
        current_folder = self.controller.state.current_folder
        folder_paths = self.folder_list.populate_view(items)
        if not isinstance(folder_paths, list):
            folder_paths = sorted(
                (item.full_path for item in items if item.is_dir),
                key=lambda path: (path.casefold(), path),
            )

        if folder_paths:
            current_folder_key = FileUtils.path_identity(current_folder or "")
            selected_folder = next(
                (
                    path
                    for path in folder_paths
                    if FileUtils.path_identity(path) == current_folder_key
                ),
                folder_paths[0],
            )
            self.log_util.debug(
                "Selecting folder after filters change",
                extra_info={
                    "current_folder": current_folder,
                    "selected_folder": selected_folder,
                },
            )
            self.folder_list.set_selected_folder(selected_folder)
            folder_changed = (
                FileUtils.path_identity(selected_folder) != current_folder_key
            )
            if folder_changed:
                self.controller.set_current_folder(selected_folder, force=True)
            # Refresh media content for the selected folder
            self.file_list.refresh(selected_folder, force=not folder_changed)
            self.image_list.refresh(selected_folder, force=not folder_changed)
        else:
            if current_folder:
                self.controller.set_current_folder("", force=True)

    def _on_file_changed(self, file_path: str) -> None:
        self.file_list.set_selected_file(file_path)
        self.media_info.set_image_path(file_path)
        self.image_list.update_image_from_item(file_path)
        video_path = self.video_player.video_finder.find_associated_video(file_path)
        self.media_info_side_view.set_media_file_path(video_path or file_path)

    def _on_folder_selected(self, folder_path: str) -> None:
        if (
            self.controller.state.current_folder == folder_path
            and self.media_info.folder_path == folder_path
        ):
            return

        self.log_util.debug(
            "Folder selected",
            extra_info={"folder_path": folder_path},
        )

        self.folder_list.set_selected_folder(folder_path)
        self.file_list.refresh(folder_path)
        self.image_list.refresh(folder_path)

        if self.image_list.selected_image_path:
            self.file_list.set_selected_file(self.image_list.selected_image_path)

        self.video_player.set_folder_path(folder_path)
        video_path = self.video_player.video_finder.find_associated_video(folder_path)
        self.media_info_side_view.set_media_file_path(video_path)
        if not folder_path:
            self.media_info.set_image_path("")
        self.media_info.refresh(folder_path, self.controller.state.current_tab)

    @staticmethod
    def _parse_window_size(value: str) -> tuple[int, int] | None:
        """Parse sizes like '1600x900' or names like 'app_size_1600x900'.

        Returns (width, height) or None on failure.
        """
        if not value or "x" not in value:
            return None

        # Allow values that include a prefix such as 'app_size_1600x900'
        if value.startswith("app_size_"):
            value = value.split("app_size_", 1)[1]

        try:
            width, height = map(int, value.split("x", 1))
        except ValueError:
            return None
        return width, height

    def _apply_window_size(self, window: QMainWindow, launch_size: str) -> None:
        if launch_size == "app_size_maximized":
            window.showMaximized()
            return

        if (
            launch_size == "app_size_last"
            and self.settings.settings_data_model.app_size
        ):
            launch_size = self.settings.settings_data_model.app_size

        parsed_size = self._parse_window_size(launch_size)
        if parsed_size is not None:
            width, height = parsed_size
            width = max(width, MIN_WINDOW_SIZE[0])
            height = max(height, MIN_WINDOW_SIZE[1])
            self.log_util.info(
                "Applying window size",
                extra_info={"width": width, "height": height},
            )
            window.resize(width, height)
            return

        window.resize(*DEFAULT_WINDOW_SIZE)

    def _apply_window_position(self, window: QMainWindow, launch_pos: str) -> None:
        if launch_pos == "app_pos_last" and self.settings.settings_data_model.app_pos:
            app_pos_coords = self.settings.settings_data_model.app_pos
            if app_pos_coords and "," in app_pos_coords:
                try:
                    x, y = map(int, app_pos_coords.split(",", 1))
                    window.move(x, y)
                except ValueError:
                    pass
                return

        if not launch_pos.startswith("app_pos_center"):
            return

        screen = QGuiApplication.primaryScreen().availableGeometry()
        window_geo = window.frameGeometry()

        if launch_pos == "app_pos_center_center":
            x = screen.left() + (screen.width() - window_geo.width()) // 2
            y = screen.top() + (screen.height() - window_geo.height()) // 2
            window.move(x, y)
        elif launch_pos == "app_pos_center_bottom":
            x = screen.left() + (screen.width() - window_geo.width()) // 2
            y = screen.top() + screen.height() - window_geo.height()
            window.move(x, y)
        elif launch_pos == "app_pos_center_top":
            x = screen.left() + (screen.width() - window_geo.width()) // 2
            y = screen.top()
            window.move(x, y)

    def resize_window(
        self,
        window: QMainWindow | None,
        app_size: str = "",
        app_pos: str = "",
        apply_resize: bool = True,
    ) -> None:
        if not window:
            self.log_util.warning("resize_window called without a window object")
            return

        self.window = window

        if apply_resize:
            launch_size = self.settings.settings_data_model.launch_app_size
            if app_size:
                launch_size = app_size
            self._apply_window_size(window, launch_size)

        launch_pos = self.settings.settings_data_model.launch_app_pos
        if app_pos:
            launch_pos = app_pos
        self._apply_window_position(window, launch_pos)
