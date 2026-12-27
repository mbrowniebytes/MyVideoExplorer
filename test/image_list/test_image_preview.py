from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication

from MyVideoExplorer.image_list.image_preview_widget import ImagePreviewWidget
from MyVideoExplorer.theme.theme import APP_THEME


class TestImagePreviewWidget:
    @pytest.fixture
    def app(self):
        return QApplication.instance() or QApplication([])

    def test_empty_preview_label_should_wrap_text_at_reduced_font_size(self, qtbot):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)

        assert widget.image_label.wordWrap()
        assert widget.image_label.font().pointSize() < APP_THEME.font_size

    def test_load_pixmap_with_missing_or_none_input_should_not_crash(self, qtbot):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)

        # Neither a missing file nor None should raise or corrupt state.
        widget.load_pixmap("non_existent_file.jpg")
        widget.load_pixmap(None)
        assert widget._pixmap is None

    def test_load_qimage_should_create_gui_pixmap_and_start_resize(self, qtbot):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)
        image = QImage(20, 10, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)

        widget.load_qimage(image)

        assert widget._pixmap is not None
        assert widget._pixmap.size().width() == 20
        assert widget._pixmap.size().height() == 10
        assert widget.timer.isActive()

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

        qtbot.waitUntil(lambda: not widget.timer.isActive())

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
        qtbot.waitUntil(lambda: not widget.timer.isActive())

        assert widget.image_label.text() == "Folder is unavailable"

    def test_widget_shutdown_should_destroy_its_active_resize_timer(self, qtbot):
        widget = ImagePreviewWidget(MagicMock())
        qtbot.addWidget(widget)
        widget._pixmap = QPixmap(2, 2)
        widget.resize_pixmap()
        assert widget.timer.isActive()

        with qtbot.waitSignal(widget.destroyed, timeout=1000):
            widget.deleteLater()
