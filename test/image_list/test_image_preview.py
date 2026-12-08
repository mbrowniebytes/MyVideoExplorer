from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from MyVideoExplorer.image_list.image_preview_widget import ImagePreviewWidget
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil


class TestImagePreviewWidget:
    @pytest.fixture
    def app(self):
        return QApplication.instance() or QApplication([])

    def test_empty_preview_label_should_wrap_text_at_reduced_font_size(self, qtbot):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)

        assert widget.image_label.wordWrap()
        assert widget.image_label.font().pointSize() < APP_THEME.font_size

    def test_load_pixmap_crash_logging(self, app):
        log_util = LogUtil().configure("debug")
        widget = ImagePreviewWidget(log_util)

        # Test loading a non-existent file or invalid pixmap
        # This might trigger a crash if not handled
        widget.load_pixmap("non_existent_file.jpg")

        # We don't expect a crash here, as we added exception handling.
        # If it crashes, the test will fail.

        # Test with None, should not crash
        widget.load_pixmap(None)

        # Check if logging happened? Hard to check without file access

    def test_show_loading_state(self, app):
        log_util = MagicMock()
        widget = ImagePreviewWidget(log_util)
        widget.show_loading_state("Wait for it...")
        assert "Loading..." in widget.image_label.text()
        assert "Wait for it..." in widget.image_label.text()
        assert widget._pixmap is None

    @pytest.mark.parametrize("state", ["loading", "empty", "reset"])
    def test_preview_state_change_should_cancel_stale_resize(self, qtbot, state):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)
        widget._pixmap = QPixmap(2, 2)
        widget.resize_pixmap()
        assert widget.timer.isActive()

        if state == "loading":
            widget.show_loading_state("Still loading")
            expected_text = "Still loading"
        elif state == "empty":
            widget.show_empty_state("Folder has no images")
            expected_text = "Folder has no images"
        else:
            widget.load_pixmap(None)
            expected_text = "No image found."

        qtbot.wait(150)

        assert not widget.timer.isActive()
        assert expected_text in widget.image_label.text()

    def test_load_pixmap_before_timer_timeout_should_show_scaled_image(
        self, qtbot, tmp_path
    ):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)
        widget.setFixedSize(100, 60)
        widget.show()
        qtbot.waitUntil(lambda: widget.image_label.width() > 0)
        source = QPixmap(20, 10)
        source.fill(Qt.GlobalColor.red)
        image_path = tmp_path / "preview.png"
        assert source.save(str(image_path))

        widget.load_pixmap(str(image_path))
        pixmap_before_scaling = widget.image_label.pixmap()
        assert pixmap_before_scaling is None or pixmap_before_scaling.isNull()

        with qtbot.waitSignal(widget.timer.timeout, timeout=1000):
            pass

        displayed_pixmap = widget.image_label.pixmap()
        assert displayed_pixmap is not None
        assert not displayed_pixmap.isNull()
        assert displayed_pixmap.size().width() == widget.image_label.width()
        assert displayed_pixmap.size().height() < widget.image_label.height()
        assert widget.timer.parent() is widget

    def test_resize_without_image_should_leave_status_message_unchanged(self, qtbot):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)
        widget.show_empty_state("Folder is unavailable")

        widget.resize_pixmap()
        qtbot.wait(150)

        assert widget.image_label.text() == "Folder is unavailable"

    def test_widget_shutdown_should_destroy_its_active_resize_timer(self, qtbot):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)
        widget._pixmap = QPixmap(2, 2)
        widget.resize_pixmap()
        assert widget.timer.isActive()

        with qtbot.waitSignal(widget.destroyed, timeout=1000):
            widget.deleteLater()
