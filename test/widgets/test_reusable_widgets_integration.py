from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from MyVideoExplorer.widgets.labels.label_angled_widget import LabelAngledWidget
from MyVideoExplorer.widgets.layouts.collapsible_box_widget import CollapsibleBoxWidget


def test_collapsible_section_can_host_an_angled_label(qtbot):
    section = CollapsibleBoxWidget("Video details", collapsed=True)
    resolution_label = LabelAngledWidget("HD", angle=-30)
    resolution_label.setObjectName("resolution_label")
    section.add_widget(resolution_label)
    section.add_widget(QLabel("1920 × 1080"))
    qtbot.addWidget(section)
    section.show()

    assert section.collapsed
    assert not section.content_area.isVisible()
    assert resolution_label.angle == -30
    assert resolution_label.sizeHint().width() > 0

    qtbot.mouseClick(section.toggle_button, Qt.MouseButton.LeftButton)

    assert not section.collapsed
    assert section.content_area.isVisible()
    assert section.content_layout.count() == 2
    assert section.content_layout.itemAt(0).widget() is resolution_label
