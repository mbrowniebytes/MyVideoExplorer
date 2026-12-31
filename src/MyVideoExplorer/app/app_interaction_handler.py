from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app_operations.app_operation_coordinator import (
    AppOperationCoordinator,
)
from MyVideoExplorer.app_operations.results.playlist_operation_result import (
    PlaylistPlayerConfig,
)
from MyVideoExplorer.app_operations.results.search_operation_result import (
    SearchItemSnapshot,
)
from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_list.folder_list import FolderList
from MyVideoExplorer.folder_nav.folder_nav import FolderNav
from MyVideoExplorer.image_list.image_list import ImageList
from MyVideoExplorer.media_info.media_info import MediaInfo
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.media_info_tabs.media_info_tabs import MediaInfoTabs
from MyVideoExplorer.media_nav_search.media_nav_search import MediaNavSearch
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    MediaNavSearchCriteria,
)
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.video_player.video_player import VideoPlayer


class AppInteractionHandler:
    """Handle UI reactions that span multiple application components."""

    def __init__(
        self,
        *,
        controller: AppController,
        db_play_history: DbPlayHistory,
        file_list: FileList,
        folder_list: FolderList,
        folder_nav: FolderNav,
        folder_nav_filters: FolderFilters,
        image_list: ImageList,
        log_util: LogUtil,
        media_info: MediaInfo,
        media_info_side_view: MediaInfoSideView,
        media_info_tabs: MediaInfoTabs,
        media_nav_search_service: MediaNavSearch,
        settings: Settings,
        video_player: VideoPlayer,
    ) -> None:
        self.controller = controller
        self.db_play_history = db_play_history
        self.file_list = file_list
        self.folder_list = folder_list
        self.folder_nav = folder_nav
        self.folder_nav_filters = folder_nav_filters
        self.image_list = image_list
        self.log_util = log_util
        self.media_info = media_info
        self.media_info_side_view = media_info_side_view
        self.media_info_tabs = media_info_tabs
        self.media_nav_search_service = media_nav_search_service
        self.settings = settings
        self.video_player = video_player
        self.operation_coordinator: AppOperationCoordinator | None = None
        self._active_media_nav_search_criteria: MediaNavSearchCriteria | None = None

    def set_operation_coordinator(self, coordinator: AppOperationCoordinator) -> None:
        self.operation_coordinator = coordinator

    def on_filter_sort_option_changed(self, _sort_option: str) -> None:
        """Keep the folder sort control aligned with the selected filter."""
        self.folder_list.select_filter_sort_mode()

    def on_tag_clicked_for_filter(self, tag: str) -> None:
        """Replace search tags and query when a media-info tag is selected."""
        self.folder_nav.clear_saved_filter()
        self.folder_list.search_for_tag(
            tag, replace_selected_tags=True, clear_query=True
        )

    def on_tag_search_requested(self, tag: str) -> None:
        """Add a tag to the existing search criteria."""
        self.folder_list.search_for_tag(tag)

    def on_create_filter_from_search(self, filters: list[FilterCriterion]) -> None:
        """Open filter settings with the criteria from the current search."""
        self.media_info_tabs.show_settings_tab()
        self.settings.open_add_filter(filters)

    def on_media_nav_search_requested(self, criteria: MediaNavSearchCriteria) -> None:
        coordinator = self.operation_coordinator
        if coordinator is not None:
            coordinator.request_search(criteria, self.media_nav_search_service)

    def on_media_nav_clear_search_requested(self) -> None:
        coordinator = self.operation_coordinator
        if coordinator is not None:
            coordinator.invalidate_search()
            coordinator.invalidate_playlist()
        self._active_media_nav_search_criteria = None
        self.folder_list.media_nav_search.show_error("")
        self.folder_nav.apply_filters()

    def on_tab_changed(self, tab_id: MediaInfoTab) -> None:
        """Refresh media information when the selected tab changes."""
        self.media_info.refresh(self.controller.state.current_folder, tab_id)

    def play_video_from_current_folder(self) -> None:
        folder_path = self.controller.state.current_folder
        if not folder_path:
            return
        self.video_player.play_folder_with_external_app(folder_path)

    def play_video_with_default_player(self) -> None:
        config = next(
            (
                player
                for player in self.settings.settings_data_model.video_player_configs
                if player["is_default"]
            ),
            None,
        )
        if config is None or config["id"] == "os_default":
            self.play_video_from_current_folder()
            return
        self.play_video_with_configured_player(config["id"])

    def play_video_with_configured_player(self, player_id: str) -> None:
        if player_id == "os_default":
            self.play_video_from_current_folder()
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

    def enqueue_filtered_playlist(self) -> None:
        """Request a playlist for videos visible in the navigation list."""
        coordinator = self.operation_coordinator
        if coordinator is None:
            return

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
        folder_order: dict[str, int] = {}
        for row in range(self.folder_list.folder_list_view.count()):
            item = self.folder_list.folder_list_view.item(row)
            folder_path = item.data(Qt.ItemDataRole.UserRole)
            if folder_path:
                folder_order[FileUtils.path_identity(folder_path)] = row

        player_config = (
            (
                str(config["id"]),
                str(config.get("executable", "")),
                str(config.get("arguments", "")),
            )
            if config is not None
            else None
        )
        coordinator.request_filtered_playlist(
            db_filter=self.folder_nav_filters.db_filter,
            media_nav_search_service=self.media_nav_search_service,
            filters=filters,
            folder_order=folder_order,
            search_criteria=self._active_media_nav_search_criteria,
            player_config=player_config,
        )

    def on_media_nav_search_started(self) -> None:
        self.folder_list.media_nav_search.show_searching()

    def on_media_nav_search_result(
        self,
        criteria: MediaNavSearchCriteria,
        item_snapshots: tuple[SearchItemSnapshot, ...],
    ) -> None:
        items = [FileUtilModel(*item) for item in item_snapshots]
        self.folder_list.media_nav_search.show_error("")
        self.on_filtered_items(items, search_criteria=criteria)

    def on_media_nav_search_error(self, request_id: int, error: str) -> None:
        self.log_util.error(
            f"Media navigation search failed: {error}",
            extra_info={"request_id": request_id},
        )
        self.folder_list.media_nav_search.show_error(f"Search failed: {error}")

    def on_filtered_playlist_result(
        self, video_paths: tuple[str, ...], config: PlaylistPlayerConfig
    ) -> None:
        paths = list(video_paths)
        self.log_util.info(f"Enqueue filtered playlist: {len(paths)} filtered videos")
        if config is None or config[0] == "os_default":
            self.video_player.enqueue_video_paths(paths)
        else:
            self.video_player.enqueue_video_paths(paths, config[1], config[2])

    def on_filtered_playlist_error(self, _request_id: int, error: str) -> None:
        self.log_util.error(f"Filtered playlist query failed: {error}")

    # Backward-compatible aliases (kept until callers migrate fully).
    _on_media_nav_search_started = on_media_nav_search_started
    _on_media_nav_search_result = on_media_nav_search_result
    _on_media_nav_search_error = on_media_nav_search_error
    _on_filtered_playlist_result = on_filtered_playlist_result
    _on_filtered_playlist_error = on_filtered_playlist_error

    def record_video_launch_started(self, file_path: str) -> None:
        """Record that the OS created a player process; playback is unobservable."""
        if not self.db_play_history.record_playback(file_path):
            self.log_util.warning(f"Could not record playback for {file_path}")
            return
        if self.media_info_side_view.media_file_path == file_path:
            self.media_info_side_view.refresh_play_history()

    def on_video_launch_failed(self, request_path: str, error: str) -> None:
        """Show a short, non-modal playback outcome in the main window."""
        target = Path(request_path).name or request_path
        if error.startswith("No video file found"):
            message = f"No video file found in {target}."
            duration_ms = 5000
        else:
            message = f"Unable to play {target}: {error}"
            duration_ms = 10000

        status_bar = getattr(self.folder_list.window(), "statusBar", None)
        if callable(status_bar):
            status_bar().showMessage(message, duration_ms)

    def on_root_refresh_failed(self, error: str) -> None:
        """Show actionable recovery guidance for root-control refresh failures."""
        message = self.settings.lang.ui.folder_list.root_controls_refresh_failed.format(
            message=error
        )
        status_bar = getattr(self.folder_list.window(), "statusBar", None)
        if callable(status_bar):
            status_bar().showMessage(message, 10000)

    def on_root_refresh_succeeded(self) -> None:
        """Clear the previous root-refresh recovery message after recovery."""
        status_bar = getattr(self.folder_list.window(), "statusBar", None)
        if callable(status_bar):
            status_bar().clearMessage()

    def on_filtered_items(
        self,
        items: list[FileUtilModel],
        *,
        search_criteria: MediaNavSearchCriteria | None = None,
    ) -> None:
        coordinator = self.operation_coordinator
        if coordinator is not None:
            coordinator.invalidate_playlist()
        if search_criteria is None:
            if coordinator is not None:
                coordinator.invalidate_search()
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
            self.file_list.refresh(selected_folder, force=not folder_changed)
            self.image_list.refresh(selected_folder, force=not folder_changed)
        elif current_folder:
            self.controller.set_current_folder("", force=True)

    def on_file_changed(self, file_path: str) -> None:
        self.file_list.set_selected_file(file_path)
        self.media_info.set_image_path(file_path)
        self.image_list.update_image_from_item(file_path)
        video_path = self.video_player.video_finder.find_associated_video(file_path)
        self.media_info_side_view.set_media_file_path(video_path or file_path)

    def on_folder_selected(self, folder_path: str) -> None:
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
