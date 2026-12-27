from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app.app_interaction_handler import AppInteractionHandler
from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel


def _make_handler():
    handler = AppInteractionHandler(
        controller=MagicMock(),
        db_play_history=MagicMock(),
        file_list=MagicMock(),
        folder_list=MagicMock(),
        folder_nav=MagicMock(),
        folder_nav_filters=MagicMock(),
        image_list=MagicMock(),
        log_util=MagicMock(),
        media_info=MagicMock(),
        media_info_side_view=MagicMock(),
        media_info_tabs=MagicMock(),
        media_nav_search_service=MagicMock(),
        settings=MagicMock(),
        video_player=MagicMock(),
    )
    return handler


@pytest.mark.parametrize(
    ("path", "error", "expected_message", "duration_ms"),
    [
        (
            "C:/Movies/movie.mkv",
            "Player unavailable",
            "Unable to play movie.mkv: Player unavailable",
            10000,
        ),
        (
            "C:/Movies/Empty",
            "No video file found for C:/Movies/Empty",
            "No video file found in Empty.",
            5000,
        ),
    ],
)
def test_video_launch_failure_should_show_non_modal_status(
    path, error, expected_message, duration_ms
):
    handler = _make_handler()
    status_bar = MagicMock()
    handler.folder_list.window.return_value.statusBar.return_value = status_bar

    handler.on_video_launch_failed(path, error)

    status_bar.showMessage.assert_called_once_with(expected_message, duration_ms)


def test_root_refresh_failure_should_show_actionable_status_and_clear_on_recovery():
    handler = _make_handler()
    handler.settings.lang = LangEn()
    status_bar = MagicMock()
    handler.folder_list.window.return_value.statusBar.return_value = status_bar

    handler.on_root_refresh_failed("build_nav_combo: invalid root")

    status_bar.showMessage.assert_called_once_with(
        "Could not refresh folder controls: build_nav_combo: invalid root. "
        "Check the configured media roots and try again.",
        10000,
    )

    handler.on_root_refresh_succeeded()

    status_bar.clearMessage.assert_called_once_with()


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
def test_filtered_items_with_folders_should_preserve_or_choose_selection(
    current_folder, items, expected_folder
):
    handler = _make_handler()
    handler.controller.state.current_folder = current_folder

    handler.on_filtered_items(items)

    handler.folder_list.populate_view.assert_called_once_with(items)
    handler.folder_list.set_selected_folder.assert_called_once_with(expected_folder)
    if expected_folder == current_folder:
        handler.controller.set_current_folder.assert_not_called()
    else:
        handler.controller.set_current_folder.assert_called_once_with(
            expected_folder, force=True
        )
    handler.file_list.refresh.assert_called_once_with(
        expected_folder, force=expected_folder == current_folder
    )
    handler.image_list.refresh.assert_called_once_with(
        expected_folder, force=expected_folder == current_folder
    )
    handler.image_list.update_image_from_folder.assert_not_called()


def test_filtered_items_without_folders_should_clear_current_selection():
    handler = _make_handler()
    handler.controller.state.current_folder = "/media/Current"

    def clear_current_folder(folder_path, force=False):
        handler.controller.state.prior_folder = handler.controller.state.current_folder
        handler.controller.state.current_folder = folder_path

    handler.controller.set_current_folder.side_effect = clear_current_folder

    handler.on_filtered_items([])
    handler.on_filtered_items([])

    assert handler.folder_list.populate_view.call_count == 2
    handler.controller.set_current_folder.assert_called_once_with("", force=True)
    assert handler.controller.state.current_folder == ""
    assert handler.controller.state.prior_folder == "/media/Current"
    handler.image_list.update_image_from_folder.assert_not_called()


def test_empty_folder_selection_should_clear_media_context():
    handler = _make_handler()
    handler.controller.state.current_folder = ""
    handler.controller.state.current_tab = MediaInfoTab.MEDIA
    handler.folder_list.folder_list_view.property.return_value = "/media/Old"
    handler.image_list.selected_image_path = ""
    handler.video_player.video_finder.find_associated_video.return_value = None
    handler.media_info_side_view.media_file_path = "/media/Old/movie.mkv"
    handler.media_info.folder_path = "/media/Old"

    handler.on_folder_selected("")

    handler.folder_list.set_selected_folder.assert_called_once_with("")
    handler.file_list.refresh.assert_called_once_with("")
    handler.image_list.refresh.assert_called_once_with("")
    handler.video_player.set_folder_path.assert_called_once_with("")
    handler.video_player.video_finder.find_associated_video.assert_called_once_with("")
    handler.media_info_side_view.set_media_file_path.assert_called_once_with(None)
    handler.media_info.set_image_path.assert_called_once_with("")
    handler.media_info.refresh.assert_called_once_with("", MediaInfoTab.MEDIA)


def test_empty_filtered_results_should_clear_context_through_controller_signal():
    signals = SignalRegistry()
    controller = AppController(MagicMock(), signals)
    controller.state.current_folder = "/media/Current"
    controller.state.current_file = "/media/Current/poster.jpg"
    controller.state.current_image = "/media/Current/poster.jpg"
    controller.state.current_tab = MediaInfoTab.SETTINGS
    handler = _make_handler()
    handler.controller = controller
    handler.folder_list.folder_list_view.property.return_value = "/media/Current"
    handler.image_list.selected_image_path = ""
    handler.video_player.video_finder.find_associated_video.return_value = None
    handler.media_info.folder_path = "/media/Current"
    signals.selected_folder_changed.connect(
        lambda payload: handler.on_folder_selected(payload.data)
    )

    handler.on_filtered_items([])

    assert controller.state.current_folder == ""
    assert controller.state.prior_folder == "/media/Current"
    assert controller.state.current_file == ""
    assert controller.state.current_image == ""
    handler.file_list.refresh.assert_called_once_with("")
    handler.image_list.refresh.assert_called_once_with("")
    handler.video_player.set_folder_path.assert_called_once_with("")
    handler.media_info.set_image_path.assert_called_once_with("")
    handler.media_info.refresh.assert_called_once_with("", MediaInfoTab.SETTINGS)


def test_playback_without_selected_folder_should_not_launch():
    handler = _make_handler()
    handler.controller.state.current_folder = ""
    handler.settings.settings_data_model.video_player_configs = [
        {"id": "vlc", "executable": "/players/vlc"}
    ]

    handler.play_video_from_current_folder()
    handler.play_video_with_configured_player("vlc")

    handler.video_player.play_folder_with_external_app.assert_not_called()
    handler.video_player.play_folder_with_player.assert_not_called()


def test_filter_sort_change_should_use_folder_list_api():
    handler = _make_handler()

    handler.on_filter_sort_option_changed("filter_sort")

    handler.folder_list.select_filter_sort_mode.assert_called_once_with()


def test_media_info_tag_click_should_replace_search_tags_and_query():
    handler = _make_handler()

    handler.on_tag_clicked_for_filter("Drama")

    handler.folder_nav.clear_saved_filter.assert_called_once_with()
    handler.folder_list.search_for_tag.assert_called_once_with(
        "Drama", replace_selected_tags=True, clear_query=True
    )


def test_settings_tag_search_should_keep_existing_search_criteria():
    handler = _make_handler()

    handler.on_tag_search_requested("Drama")

    handler.folder_list.search_for_tag.assert_called_once_with("Drama")


def test_create_filter_from_search_should_open_settings():
    handler = _make_handler()
    filters = [{"filter": "Tag", "value": "Drama"}]

    handler.on_create_filter_from_search(filters)

    handler.media_info_tabs.show_settings_tab.assert_called_once_with()
    handler.settings.open_add_filter.assert_called_once_with(filters)


def test_clear_search_should_invalidate_requests_and_refresh_filters():
    handler = _make_handler()
    handler._active_media_nav_search_criteria = MagicMock()
    coordinator = MagicMock()
    handler.set_operation_coordinator(coordinator)

    handler.on_media_nav_clear_search_requested()

    coordinator.invalidate_search.assert_called_once_with()
    coordinator.invalidate_playlist.assert_called_once_with()
    assert handler._active_media_nav_search_criteria is None
    handler.folder_list.media_nav_search.show_error.assert_called_once_with("")
    handler.folder_nav.apply_filters.assert_called_once_with()
