from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from MyVideoExplorer.app.app_signal_wiring import AppSignalWiring


def _make_wiring():
    components = {
        name: MagicMock()
        for name in (
            "controller",
            "file_list",
            "folder_list",
            "folder_nav",
            "folder_nav_filters",
            "image_list",
            "image_list_view",
            "interaction_handler",
            "media_info",
            "media_info_side_view",
            "media_info_tabs",
            "resize_window",
            "settings",
            "signals",
            "video_player",
        )
    }
    player_configs = [{"id": "vlc"}]
    components["settings"].settings_data_model.video_player_configs = player_configs
    wiring = AppSignalWiring(**components)
    return wiring, components, player_configs


def test_user_input_signals_should_update_controller_and_components():
    wiring, components, _player_configs = _make_wiring()

    wiring.wire_all_signals()

    root_folder_slot = components[
        "folder_nav"
    ].root_folder_changed.connect.call_args.args[0]
    root_folder_slot(SimpleNamespace(data=["/media/Movies"]))
    components["controller"].set_root_folders.assert_called_once_with(["/media/Movies"])
    components["media_info_tabs"].tab_selection_changed.connect.assert_called_once_with(
        components["controller"].set_current_tab
    )


def test_controller_output_signals_should_reach_interaction_handler():
    wiring, components, _player_configs = _make_wiring()

    wiring.wire_all_signals()

    selected_folder_slot = components[
        "signals"
    ].selected_folder_changed.connect.call_args.args[0]
    selected_folder_slot(SimpleNamespace(data="/media/Movies"))
    components["interaction_handler"].on_folder_selected.assert_called_once_with(
        "/media/Movies"
    )

    components[
        "settings"
    ].settings_data_model.window_pos_changed.connect.call_args.args[0](
        SimpleNamespace(data="125,250")
    )
    components["resize_window"].assert_called_once_with(
        app_pos="125,250", apply_resize=False
    )


def test_component_signals_should_connect_to_interaction_handler():
    wiring, components, player_configs = _make_wiring()

    wiring.wire_all_signals()

    handler = components["interaction_handler"]
    components[
        "folder_list"
    ].media_nav_search_requested.connect.assert_called_once_with(
        handler.on_media_nav_search_requested
    )
    components[
        "folder_list"
    ].enqueue_playlist_requested.connect.assert_called_once_with(
        handler.enqueue_filtered_playlist
    )
    components[
        "image_list_view"
    ].title_widget.set_video_players.assert_called_once_with(player_configs)


def test_video_launch_failure_should_route_to_interaction_handler():
    wiring, components, _player_configs = _make_wiring()

    wiring.wire_all_signals()

    components["video_player"].video_launch_failed.connect.assert_called_once_with(
        components["interaction_handler"].on_video_launch_failed
    )


def test_root_refresh_failures_and_recovery_should_route_to_interaction_handler():
    wiring, components, _player_configs = _make_wiring()

    wiring.wire_all_signals()

    handler = components["interaction_handler"]
    components["folder_nav"].root_refresh_failed.connect.assert_called_once_with(
        handler.on_root_refresh_failed
    )
    components["folder_nav"].root_refresh_succeeded.connect.assert_called_once_with(
        handler.on_root_refresh_succeeded
    )
