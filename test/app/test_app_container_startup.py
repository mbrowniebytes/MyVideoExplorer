from __future__ import annotations

import contextlib
import json
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from MyVideoExplorer.app import app_container as app_container_module
from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.app.app_signals_model import SignalPayload

_CONTAINER_PATCHES = [
    "MyVideoExplorer.app.app_container.FolderFilters",
    "MyVideoExplorer.app.app_container.FolderNav",
    "MyVideoExplorer.app.app_container.FolderList",
    "MyVideoExplorer.app.app_container.FileList",
    "MyVideoExplorer.app.app_container.MediaInfoView",
    "MyVideoExplorer.app.app_container.MediaInfoSideView",
    "MyVideoExplorer.app.app_container.MediaInfo",
    "MyVideoExplorer.app.app_container.ImageListView",
    "MyVideoExplorer.app.app_container.ImageList",
    "MyVideoExplorer.app.app_container.MediaInfoTabs",
]


@pytest.fixture
def mock_log():
    return MagicMock()


@pytest.fixture
def container_patches(mock_log, monkeypatch, tmp_path):
    """Return an ExitStack with all container dependency patches applied (no Settings)."""
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.DEFAULT_FILTER_DB_PATH",
        tmp_path / "filter_catalog.db",
    )
    with contextlib.ExitStack() as stack:
        stack.enter_context(
            patch(
                "MyVideoExplorer.utils.logging.log_util.LogUtil.get_default",
                return_value=mock_log,
            )
        )
        mock_log.configure.return_value = mock_log
        for target in _CONTAINER_PATCHES:
            stack.enter_context(patch(target))
        yield stack, mock_log


def _make_container(container_patches):
    """Create a QMainWindow and AppContainer inside the patched context."""
    window = QMainWindow()
    container = AppContainer(window)
    return window, container


def test_play_history_should_record_only_after_player_process_starts(
    container_patches,
):
    QApplication.instance() or QApplication([])
    patches, _mock_log = container_patches
    _, container = _make_container(patches)
    container.db_play_history.record_playback = MagicMock(return_value=True)
    file_path = "C:/media/movie.mkv"

    assert not hasattr(container.video_player, "video_played")

    container.video_player.video_launch_started.emit(file_path)
    container.db_play_history.record_playback.assert_called_once_with(file_path)


def test_app_container_should_inject_settings_state_into_media_info_side_view(
    container_patches,
):
    QApplication.instance() or QApplication([])
    patches, _mock_log = container_patches
    _, container = _make_container(patches)

    media_info_side_view = cast(MagicMock, app_container_module.MediaInfoSideView)
    _args, kwargs = media_info_side_view.call_args

    assert kwargs["settings_state"] is container.settings.settings_data_model
    assert kwargs["tag_state"] is container.settings.settings_data_model


def test_app_container_should_inject_shared_database_service_into_tag_store(
    container_patches,
):
    QApplication.instance() or QApplication([])
    patches, _mock_log = container_patches
    _, container = _make_container(patches)

    assert container.db_tags.db_service is container.db_service


def test_app_container_should_close_partial_resources_when_initialization_fails(
    monkeypatch,
):
    QApplication.instance() or QApplication([])
    file_util = MagicMock()
    video_player = MagicMock()
    operation_coordinator = MagicMock()
    log_util = MagicMock()
    error = RuntimeError("component initialization failed")

    def fail_initialization(self, _window):
        self.log_util = log_util
        self.file_util = file_util
        self.video_player = video_player
        self.operation_coordinator = operation_coordinator
        raise error

    monkeypatch.setattr(AppContainer, "_initialize", fail_initialization)

    with pytest.raises(RuntimeError) as raised:
        AppContainer(QMainWindow())

    assert raised.value is error
    file_util.close.assert_called_once_with()
    operation_coordinator.shutdown.assert_called_once_with()
    video_player.shutdown.assert_called_once_with()
    log_util.close.assert_called_once_with()


def test_app_container_should_close_operation_coordinator_on_application_quit(
    container_patches, monkeypatch
):
    QApplication.instance() or QApplication([])
    patches, _mock_log = container_patches
    application = MagicMock()
    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.QCoreApplication",
        MagicMock(instance=MagicMock(return_value=application)),
    )

    _window, container = _make_container(patches)
    container.operation_coordinator.shutdown = MagicMock()
    quit_signal = application.aboutToQuit
    quit_handler = next(
        call.args[0]
        for call in quit_signal.connect.call_args_list
        if call.args[0] == container.close_operation_workers
    )
    quit_handler()

    container.operation_coordinator.shutdown.assert_called_once_with()


def test_app_container_creates_settings_app_from_defaults(
    tmp_path, monkeypatch, mock_log
):
    QApplication.instance() or QApplication([])

    cfg_dir = tmp_path / "cfg"
    defaults_app_file = tmp_path / "defaults_app.json"
    settings_app_file = cfg_dir / "settings_app.json"

    default_data = {
        "auto_select_folder": "auto_select_prior_folder",
        "launch_app_size": "app_size_1200x800",
        "launch_app_pos": "app_pos_center_center",
        "show_loading_screen": True,
        "log_level": "info",
    }
    defaults_app_file.write_text(json.dumps(default_data), encoding="utf-8")

    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.SETTINGS_APP_FILE", settings_app_file
    )

    with contextlib.ExitStack() as stack:
        stack.enter_context(
            patch(
                "MyVideoExplorer.utils.logging.log_util.LogUtil.get_default",
                return_value=mock_log,
            )
        )
        mock_log.configure.return_value = mock_log
        stack.enter_context(patch("MyVideoExplorer.app.app_container.Settings"))
        for target in _CONTAINER_PATCHES:
            stack.enter_context(patch(target))
        _, container = _make_container(stack)

    assert settings_app_file.exists()
    saved_data = json.loads(settings_app_file.read_text(encoding="utf-8"))
    assert saved_data == default_data
    assert container.log_util == mock_log
    # Ensure error was not called for missing configuration file
    for call in mock_log.error.call_args_list:
        assert "Failed to load" not in str(call)
        assert "Error loading configuration" not in str(call)


def test_app_container_preserves_existing_settings_app(tmp_path, monkeypatch, mock_log):
    QApplication.instance() or QApplication([])

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    defaults_app_file = tmp_path / "defaults_app.json"
    settings_app_file = cfg_dir / "settings_app.json"

    default_data = {
        "log_level": "info",
    }
    defaults_app_file.write_text(json.dumps(default_data), encoding="utf-8")

    custom_data = {
        "log_level": "debug",
    }
    settings_app_file.write_text(json.dumps(custom_data), encoding="utf-8")

    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.SETTINGS_APP_FILE", settings_app_file
    )

    with contextlib.ExitStack() as stack:
        stack.enter_context(
            patch(
                "MyVideoExplorer.utils.logging.log_util.LogUtil.get_default",
                return_value=mock_log,
            )
        )
        mock_log.configure.return_value = mock_log
        stack.enter_context(patch("MyVideoExplorer.app.app_container.Settings"))
        for target in _CONTAINER_PATCHES:
            stack.enter_context(patch(target))
        _, _ = _make_container(stack)

    saved_data = json.loads(settings_app_file.read_text(encoding="utf-8"))
    assert saved_data["log_level"] == "debug"
    mock_log.configure.assert_called_with("debug")


def test_app_startup_and_initialization_applies_window_size_once(
    tmp_path, monkeypatch, container_patches
):
    QApplication.instance() or QApplication([])

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    defaults_app_file = tmp_path / "defaults_app.json"
    settings_app_file = cfg_dir / "settings_app.json"

    default_data = {
        "launch_app_size": "app_size_1600x900",
        "launch_app_pos": "app_pos_center_center",
        "log_level": "info",
    }
    defaults_app_file.write_text(json.dumps(default_data), encoding="utf-8")
    settings_app_file.write_text(json.dumps(default_data), encoding="utf-8")

    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.SETTINGS_APP_FILE", settings_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.SETTINGS_APP_FILE", settings_app_file
    )
    monkeypatch.setattr("MyVideoExplorer.settings.settings_state.CFG_DIR", cfg_dir)

    _, mock_log = container_patches
    window, container = _make_container(container_patches)

    # Count how many times "Applying window size" was logged during container init
    apply_size_logs = [
        call
        for call in mock_log.info.call_args_list
        if len(call.args) > 0 and call.args[0] == "Applying window size"
    ]
    assert len(apply_size_logs) == 1
    assert apply_size_logs[0].kwargs["extra_info"] == {"width": 1600, "height": 900}

    # Verify initialize() does not reapply window size
    mock_log.info.reset_mock()
    from MyVideoExplorer.app.app_state_handler import AppStateHandler

    handler = AppStateHandler(container, window)
    handler.initialize()

    apply_size_after = [
        call
        for call in mock_log.info.call_args_list
        if len(call.args) > 0 and call.args[0] == "Applying window size"
    ]
    assert len(apply_size_after) == 0


def test_window_pos_changed_does_not_reapply_window_size(
    tmp_path, monkeypatch, container_patches
):
    QApplication.instance() or QApplication([])

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    defaults_app_file = tmp_path / "defaults_app.json"
    settings_app_file = cfg_dir / "settings_app.json"

    default_data = {
        "launch_app_size": "app_size_1600x900",
        "launch_app_pos": "app_pos_center_center",
        "log_level": "info",
    }
    defaults_app_file.write_text(json.dumps(default_data), encoding="utf-8")
    settings_app_file.write_text(json.dumps(default_data), encoding="utf-8")

    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.SETTINGS_APP_FILE", settings_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.SETTINGS_APP_FILE", settings_app_file
    )
    monkeypatch.setattr("MyVideoExplorer.settings.settings_state.CFG_DIR", cfg_dir)

    _, mock_log = container_patches
    _, container = _make_container(container_patches)

    mock_log.info.reset_mock()
    from MyVideoExplorer.app.app_signals import SignalPayload

    container.settings.settings_data_model.window_pos_changed.emit(
        SignalPayload(sender="test", data="app_pos_center_center")
    )

    apply_size_logs = [
        call
        for call in mock_log.info.call_args_list
        if len(call.args) > 0 and call.args[0] == "Applying window size"
    ]
    assert len(apply_size_logs) == 0


def test_media_root_change_updates_controller_once(
    tmp_path, monkeypatch, container_patches
):
    QApplication.instance() or QApplication([])

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    defaults_app_file = tmp_path / "defaults_app.json"
    settings_app_file = cfg_dir / "settings_app.json"
    default_data = {
        "launch_app_size": "app_size_1600x900",
        "launch_app_pos": "app_pos_center_center",
        "log_level": "info",
    }
    defaults_app_file.write_text(json.dumps(default_data), encoding="utf-8")
    settings_app_file.write_text(json.dumps(default_data), encoding="utf-8")

    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.app.app_container.SETTINGS_APP_FILE", settings_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.DEFAULTS_APP_FILE", defaults_app_file
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.SETTINGS_APP_FILE", settings_app_file
    )
    monkeypatch.setattr("MyVideoExplorer.settings.settings_state.CFG_DIR", cfg_dir)

    _, container = _make_container(container_patches)
    roots = ["/media/Movies", "/media/TV"]
    set_root_folders = MagicMock(wraps=container.controller.set_root_folders)
    container.controller.set_root_folders = set_root_folders
    emitted_root_changes = []
    container.signals.root_folders_changed.connect(emitted_root_changes.append)

    with patch(
        "MyVideoExplorer.app.app_controller.FileUtils.normalize_path",
        side_effect=lambda path: path,
    ):
        container.settings.media_settings_tab.root_folders_changed.emit(
            SignalPayload(data=roots, sender="test")
        )

    set_root_folders.assert_called_once_with(roots)
    assert len(emitted_root_changes) == 1
    assert emitted_root_changes[0].data == roots
    assert container.controller.state.root_folders == roots
    container.folder_nav.set_root_folders.assert_called_once_with(roots)
