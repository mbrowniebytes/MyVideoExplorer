from __future__ import annotations

from collections.abc import Callable
from typing import Any

from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app.app_interaction_handler import AppInteractionHandler
from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_list.folder_list import FolderList
from MyVideoExplorer.folder_nav.folder_nav import FolderNav
from MyVideoExplorer.image_list.image_list import ImageList
from MyVideoExplorer.image_list.image_list_view import ImageListView
from MyVideoExplorer.media_info.media_info import MediaInfo
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.media_info_tabs.media_info_tabs import MediaInfoTabs
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.video_player.video_player import VideoPlayer


class AppSignalWiring:
    """Connect application signals without taking ownership of their components."""

    def __init__(
        self,
        *,
        controller: AppController,
        file_list: FileList,
        folder_list: FolderList,
        folder_nav: FolderNav,
        folder_nav_filters: FolderFilters,
        image_list: ImageList,
        image_list_view: ImageListView,
        interaction_handler: AppInteractionHandler,
        media_info: MediaInfo,
        media_info_side_view: MediaInfoSideView,
        media_info_tabs: MediaInfoTabs,
        resize_window: Callable[..., None],
        settings: Settings,
        signals: SignalRegistry,
        video_player: VideoPlayer,
    ) -> None:
        self._controller = controller
        self._file_list = file_list
        self._folder_list = folder_list
        self._folder_nav = folder_nav
        self._folder_nav_filters = folder_nav_filters
        self._image_list = image_list
        self._image_list_view = image_list_view
        self._interaction_handler = interaction_handler
        self._media_info = media_info
        self._media_info_side_view = media_info_side_view
        self._media_info_tabs = media_info_tabs
        self._resize_window = resize_window
        self._settings = settings
        self._signals = signals
        self._video_player = video_player

    def wire_all_signals(self) -> None:
        """Connect user intents, controller outputs, and component interactions."""
        self._wire_user_inputs()
        self._wire_controller_outputs()
        self._wire_component_interactions()

    @staticmethod
    def _connect(signal: Any, slot: Callable[..., None]) -> None:
        signal.connect(slot)

    def _wire_user_inputs(self) -> None:
        """User interactions → Controller state."""
        self._connect(
            self._folder_nav.root_folder_changed,
            lambda p: self._controller.set_root_folders(p.data),
        )
        self._connect(
            self._folder_nav.selected_folder_changed,
            lambda p: self._controller.set_current_folder(p.data),
        )
        self._connect(
            self._folder_list.folder_selected_intent,
            lambda p: self._controller.set_current_folder(p.data),
        )
        self._connect(
            self._folder_list.folder_navigation_requested,
            lambda p: self._controller.set_current_folder(p.data),
        )
        self._connect(
            self._file_list.file_selected_intent,
            lambda payload: self._controller.set_current_file(payload.data),
        )
        self._connect(
            self._image_list.image_selected_intent,
            lambda p: self._controller.set_current_file(p.data),
        )
        self._connect(
            self._media_info_tabs.tab_selection_changed,
            self._controller.set_current_tab,
        )
        self._connect(
            self._settings.media_settings_tab.changed,
            lambda p: self._folder_list.refresh_icons(),
        )
        self._connect(
            self._settings.media_settings_tab.root_folders_changed,
            lambda p: self._controller.set_root_folders(p.data),
        )
        self._connect(
            self._folder_nav_filters.loading_started,
            self._folder_list.show_loading_state,
        )

    def _wire_controller_outputs(self) -> None:
        """Controller state changes → Component refreshes."""
        self._connect(
            self._signals.root_folders_changed,
            lambda p: self._folder_nav.set_root_folders(p.data),
        )
        self._connect(
            self._signals.selected_folder_changed,
            lambda p: self._interaction_handler._on_folder_selected(p.data),
        )
        self._connect(
            self._signals.file_changed,
            lambda p: self._interaction_handler._on_file_changed(p.data),
        )
        self._connect(
            self._signals.image_changed,
            lambda p: self._image_list.set_selected_image(p.data),
        )
        self._connect(
            self._signals.tab_changed,
            lambda p: self._interaction_handler._on_tab_changed(p.data),
        )
        self._connect(
            self._settings.settings_data_model.settings_changed,
            lambda p: self._folder_list.refresh_icons(),
        )
        self._connect(
            self._settings.settings_data_model.window_size_changed,
            lambda p: self._resize_window(p.data),
        )
        self._connect(
            self._settings.settings_data_model.window_pos_changed,
            lambda p: self._resize_window(app_pos=p.data, apply_resize=False),
        )

    def _wire_component_interactions(self) -> None:
        """Component-to-component interactions (local, not via controller)."""
        self._connect(
            self._image_list.wheel_step,
            lambda p: self._folder_list.select_next_folder(p.data),
        )
        self._connect(
            self._image_list.context_menu_requested,
            lambda p: self._image_list.request_next_image(),
        )
        self._connect(
            self._image_list.double_click_requested,
            lambda p: self._interaction_handler._play_video_with_default_player(),
        )
        self._connect(
            self._image_list_view.play_video_requested,
            lambda p: self._interaction_handler._play_video_from_current_folder(),
        )
        self._connect(
            self._video_player.video_launch_started,
            self._interaction_handler._record_video_launch_started,
        )
        self._connect(
            self._video_player.video_launch_failed,
            self._interaction_handler._on_video_launch_failed,
        )
        self._connect(
            self._media_info.play_video_requested,
            lambda p: self._interaction_handler._play_video_from_current_folder(),
        )
        title_widget = self._image_list_view.title_widget
        title_widget.set_video_players(
            self._settings.settings_data_model.video_player_configs
        )
        self._connect(
            title_widget.video_player_requested,
            self._interaction_handler._play_video_with_configured_player,
        )
        self._connect(
            self._settings.player_settings_tab.player_configurations_changed,
            lambda p: title_widget.set_video_players(p),
        )
        self._connect(
            self._folder_nav.filtered_items_updated,
            lambda p: self._interaction_handler._on_filtered_items(p.data),
        )
        self._connect(self._folder_nav.filter_failed, self._folder_list.show_scan_error)
        self._connect(
            self._folder_list.clear_filter_requested,
            self._folder_nav.clear_saved_filter,
        )
        self._connect(
            self._folder_list.folder_sort_changed,
            self._folder_nav_filters.set_folder_sort_option,
        )
        self._connect(
            self._folder_nav_filters.filter_sort_label_changed,
            self._folder_list.set_filter_sort_label,
        )
        self._connect(
            self._folder_nav_filters.filter_sort_option_changed,
            self._interaction_handler._on_filter_sort_option_changed,
        )
        self._connect(
            self._folder_nav_filters.saved_filter_selection_changed,
            self._folder_list.set_clear_filter_enabled,
        )
        self._connect(
            self._folder_list.media_nav_search_requested,
            self._interaction_handler._on_media_nav_search_requested,
        )
        self._connect(
            self._folder_list.media_nav_clear_search_requested,
            self._interaction_handler._on_media_nav_clear_search_requested,
        )
        self._connect(
            self._media_info_side_view.tag_clicked,
            self._interaction_handler._on_tag_clicked_for_filter,
        )
        self._connect(
            self._settings.tags_settings_tab.tag_cloud_settings.tag_search_requested,
            self._interaction_handler._on_tag_search_requested,
        )
        self._connect(
            self._folder_list.media_nav_search.create_filter_requested,
            self._interaction_handler._on_create_filter_from_search,
        )
        self._connect(
            self._folder_list.enqueue_playlist_requested,
            self._interaction_handler._enqueue_filtered_playlist,
        )
        self._connect(
            self._folder_nav.enqueue_playlist_requested,
            self._interaction_handler._enqueue_filtered_playlist,
        )
