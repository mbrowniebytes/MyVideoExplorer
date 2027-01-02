from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab


class TestAppController:
    @pytest.fixture
    def controller(self):
        mock_log = MagicMock()
        signals = SignalRegistry()
        return AppController(mock_log, signals)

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

    @pytest.mark.parametrize(
        ("method_name", "signal_name", "state_attr", "value"),
        [
            ("set_current_file", "file_changed", "current_file", "/file.txt"),
            ("set_current_image", "image_changed", "current_image", "/img.jpg"),
            ("set_current_tab", "tab_changed", "current_tab", MediaInfoTab.INFO),
        ],
    )
    def test_set_current_value_should_update_state_and_emit_signal(
        self, controller, qtbot, method_name, signal_name, state_attr, value
    ):
        with qtbot.waitSignal(getattr(controller.signals, signal_name)) as blocker:
            getattr(controller, method_name)(value)

        assert getattr(controller.state, state_attr) == value
        assert isinstance(blocker.args[0], SignalPayload)
        assert blocker.args[0].data == value

    def test_reselect_current_folder_should_not_emit(self, controller):
        controller.set_root_folders(["/root"])

        emitted = []
        controller.signals.selected_folder_changed.connect(
            lambda payload: emitted.append(payload.data)
        )
        controller.set_current_folder("/root")

        assert emitted == []
