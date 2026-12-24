from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QTabWidget, QWidget

from MyVideoExplorer.widgets.layouts.right_aligned_tab_bar import RightAlignedTabBar


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    return app


def test_right_aligned_tab_bar_should_place_spacer_between_tab_groups(app, qtbot):
    tab_widget = QTabWidget()
    qtbot.addWidget(tab_widget)
    tab_widget.resize(800, 600)  # Resize the tab widget
    tab_bar = RightAlignedTabBar(tab_widget)
    tab_widget.setTabBar(tab_bar)
    tab_widget.addTab(QWidget(), "Tab 1")
    tab_widget.addTab(QWidget(), "Tab 2")
    tab_widget.addTab(QWidget(), "")
    tab_widget.addTab(QWidget(), "Settings")
    tab_widget.setTabEnabled(2, False)
    tab_widget.show()
    qtbot.waitUntil(lambda: tab_bar.width() == tab_widget.contentsRect().width())

    spacer_rect = tab_bar.tabRect(2)
    settings_rect = tab_bar.tabRect(3)
    assert spacer_rect.width() > 0
    assert settings_rect.right() >= tab_bar.width() - 2


def test_right_aligned_tab_bar_should_relayout_when_spacer_changes(app, qtbot):
    tab_widget = QTabWidget()
    qtbot.addWidget(tab_widget)
    tab_widget.resize(640, 300)
    tab_bar = RightAlignedTabBar(tab_widget)
    tab_widget.setTabBar(tab_bar)
    for label in ("", "First", "Second"):
        tab_widget.addTab(QWidget(), label)
    tab_bar.setSpacerIndex(0)
    tab_widget.show()
    qtbot.waitUntil(lambda: tab_bar.width() == tab_widget.contentsRect().width())

    assert tab_bar.tabRect(1).left() > tab_bar.tabRect(0).left()
    assert tab_bar.tabRect(2).right() >= tab_bar.width() - 2

    tab_bar.setSpacerIndex(1)
    qtbot.waitUntil(lambda: tab_bar.tabRect(1).width() > 100)

    assert tab_bar.isTabEnabled(0)
    assert not tab_bar.isTabEnabled(1)
    assert tab_bar.tabRect(0).left() == 0
    assert tab_bar.tabRect(2).right() >= tab_bar.width() - 2


def test_right_aligned_tab_bar_should_preserve_unmanaged_disabled_tabs(app, qtbot):
    tab_bar = RightAlignedTabBar()
    qtbot.addWidget(tab_bar)
    for label in ("Disabled", "First spacer", "Second spacer"):
        tab_bar.addTab(label)
    tab_bar.setTabEnabled(0, False)

    tab_bar.setSpacerIndex(1)
    tab_bar.setSpacerIndex(1)
    tab_bar.setSpacerIndex(2)

    assert not tab_bar.isTabEnabled(0)
    assert tab_bar.isTabEnabled(1)
    assert not tab_bar.isTabEnabled(2)


def test_right_aligned_tab_bar_should_handle_two_tab_default_spacer(app, qtbot):
    tab_widget = QTabWidget()
    qtbot.addWidget(tab_widget)
    tab_widget.resize(500, 300)
    tab_bar = RightAlignedTabBar(tab_widget)
    tab_widget.setTabBar(tab_bar)
    tab_widget.addTab(QWidget(), "")
    tab_widget.addTab(QWidget(), "Only content tab")
    tab_widget.setTabEnabled(0, False)
    tab_widget.show()
    qtbot.waitUntil(lambda: tab_bar.width() == tab_widget.contentsRect().width())

    assert tab_bar.tabRect(0).width() > 100
    assert tab_bar.tabRect(1).right() >= tab_bar.width() - 2
