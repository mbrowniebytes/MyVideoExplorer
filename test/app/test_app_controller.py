from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.app.app_signals_model import SignalPayload
from MyVideoExplorer.app.app_state import AppState
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab


class TestAppController:
    @pytest.fixture
    def controller(self):
        mock_log = MagicMock()
        signals = SignalRegistry()
        return AppController(mock_log, signals)

    def test_initialization(self, controller):
        assert isinstance(controller.state, AppState)
        assert controller.state.root_folder == ""

    def test_set_root_folders(self, controller, qtbot):
        with patch(
            "MyVideoExplorer.app.app_controller.FileUtils.normalize_path",
            side_effect=lambda x: x,
        ):
            with qtbot.waitSignal(controller.signals.root_folders_changed) as blocker:
                controller.set_root_folders(["/root"])

            assert controller.state.root_folder == "/root"
            assert controller.state.current_folder == "/root"
            assert isinstance(blocker.args[0], SignalPayload)
            assert blocker.args[0].data == ["/root"]

    def test_root_folder_identity_should_preserve_symlink_aliases(self, controller):
        roots = controller._normalize_folder_paths(["/media/linked", "/mnt/media"])

        assert roots == ["/media/linked", "/mnt/media"]

    def test_root_folder_case_identity_should_follow_host_rules(self, controller):
        roots = controller._normalize_folder_paths(["/Media", "/media"])

        if os.name == "nt":
            assert roots == ["/Media"]
        else:
            assert roots == ["/Media", "/media"]

    def test_set_current_file(self, controller, qtbot):
        with qtbot.waitSignal(controller.signals.file_changed) as blocker:
            controller.set_current_file("/file.txt")

        assert controller.state.current_file == "/file.txt"
        assert isinstance(blocker.args[0], SignalPayload)
        assert blocker.args[0].data == "/file.txt"

    def test_reselect_current_folder_should_not_emit(self, controller):
        controller.set_root_folders(["/root"])

        emitted = []
        controller.signals.selected_folder_changed.connect(
            lambda payload: emitted.append(payload.data)
        )
        controller.set_current_folder("/root")

        assert emitted == []

    def test_set_current_tab(self, controller, qtbot):
        with qtbot.waitSignal(controller.signals.tab_changed) as blocker:
            controller.set_current_tab(MediaInfoTab.INFO)

        assert controller.state.current_tab is MediaInfoTab.INFO
        assert isinstance(blocker.args[0], SignalPayload)
        assert blocker.args[0].data is MediaInfoTab.INFO

    def test_selection_changed_emitted(self, controller, qtbot):
        with qtbot.waitSignal(controller.signals.image_changed):
            controller.set_current_image("/img.jpg")
