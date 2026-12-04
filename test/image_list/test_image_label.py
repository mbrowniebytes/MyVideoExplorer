from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QWheelEvent

from MyVideoExplorer.image_list.image_label import ImageLabel
from MyVideoExplorer.utils.logging.log_util import LogUtil


class TestImageLabel:
    @pytest.fixture
    def image_label(self, qtbot):
        log_util = LogUtil().configure("error")
        label = ImageLabel(log_util)
        qtbot.addWidget(label)
        return label

    def test_initialization(self, image_label):
        assert image_label.alignment() == Qt.AlignmentFlag.AlignCenter
        assert (
            image_label.sizePolicy().horizontalPolicy()
            == pytest.importorskip("PySide6.QtWidgets").QSizePolicy.Policy.Expanding
        )

    def test_wheel_event_emits_signal(self, image_label, qtbot):
        # Mocking wheel event
        with qtbot.waitSignal(image_label.wheel_step) as blocker:
            # Positive delta (scroll up) -> step -1
            event = QWheelEvent(
                QPoint(0, 0),
                QPoint(0, 0),
                QPoint(0, 0),
                QPoint(0, 120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            image_label.wheelEvent(event)
        assert blocker.args[0].data == -1

        with qtbot.waitSignal(image_label.wheel_step) as blocker:
            # Negative delta (scroll down) -> step 1
            event = QWheelEvent(
                QPoint(0, 0),
                QPoint(0, 0),
                QPoint(0, 0),
                QPoint(0, -120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            image_label.wheelEvent(event)
        assert blocker.args[0].data == 1

    def test_mouse_press_right_button_emits_signal(self, image_label, qtbot):
        with qtbot.waitSignal(image_label.context_menu_requested) as blocker:
            qtbot.mousePress(image_label, Qt.MouseButton.RightButton)
        assert blocker.signal_triggered

    def test_mouse_double_click_emits_signal(self, image_label, qtbot):
        with qtbot.waitSignal(image_label.double_click_requested) as blocker:
            qtbot.mouseDClick(image_label, Qt.MouseButton.LeftButton)
        assert blocker.signal_triggered
