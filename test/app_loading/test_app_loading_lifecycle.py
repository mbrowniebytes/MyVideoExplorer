from __future__ import annotations

import logging
from typing import cast
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget

from MyVideoExplorer.app_loading import app_loading
from MyVideoExplorer.app_loading.app_loading import AppLoadingWidget
from MyVideoExplorer.app_loading.app_loading_controller import AppLoadingController


def test_top_level_splash_should_fade_and_be_deleted(qtbot):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)

    controller.show_top_level(None, qapp)

    assert widget.isVisible()
    with qtbot.waitSignal(widget.destroyed, timeout=2000):
        controller.remove(None, qapp, duration=0)


def test_overlay_should_resize_and_remove_without_destroying_main_widget(qtbot):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    window = QMainWindow()
    main_widget = QWidget()
    qtbot.addWidget(window)
    window.resize(320, 240)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)

    container = controller.create_overlay(window, main_widget, qapp)
    window.show()
    qtbot.waitUntil(lambda: widget.geometry() == container.rect())
    window.resize(640, 480)
    qtbot.waitUntil(lambda: widget.geometry() == container.rect())

    with qtbot.waitSignal(widget.destroyed, timeout=2000):
        controller.remove(container, qapp, duration=0)

    assert window.centralWidget() is container
    assert main_widget.parentWidget() is container


def test_splash_attribute_failure_should_be_logged_and_continue_showing(
    qtbot, monkeypatch, caplog
):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)

    def fail_attribute(*_args, **_kwargs):
        raise RuntimeError("attribute unavailable")

    monkeypatch.setattr(AppLoadingWidget, "setAttribute", fail_attribute)

    with caplog.at_level(logging.WARNING):
        controller.show_top_level(None, qapp)

    assert widget.isVisible()
    assert "translucent background" in caplog.text


def test_overlay_resize_failure_should_be_logged(qtbot, monkeypatch, caplog):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    window = QMainWindow()
    main_widget = QWidget()
    qtbot.addWidget(window)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)
    container = controller.create_overlay(window, main_widget, qapp)

    def fail_geometry(*_args, **_kwargs):
        raise RuntimeError("resize unavailable")

    monkeypatch.setattr(AppLoadingWidget, "setGeometry", fail_geometry)

    with caplog.at_level(logging.WARNING):
        window.show()
        window.resize(640, 480)
        qapp.processEvents()

    assert "resize" in caplog.text
    controller.remove(container, qapp, duration=0)


def test_overlay_creation_failure_should_log_and_restore_main_widget(
    qtbot, monkeypatch, caplog
):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    window = QMainWindow()
    main_widget = QWidget()
    qtbot.addWidget(window)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)

    def fail_install_event_filter(*_args, **_kwargs):
        raise RuntimeError("resize filter unavailable")

    monkeypatch.setattr(QWidget, "installEventFilter", fail_install_event_filter)

    with caplog.at_level(logging.WARNING):
        with pytest.raises(RuntimeError, match="resize filter unavailable"):
            controller.create_overlay(window, main_widget, qapp)

    assert "Unable to create splash overlay" in caplog.text
    assert window.centralWidget() is None
    assert main_widget.parentWidget() is None
    with qtbot.waitSignal(widget.destroyed, timeout=2000):
        qapp.processEvents()


def test_overlay_rollback_should_retain_container_if_main_widget_cannot_be_restored(
    qtbot, monkeypatch, caplog
):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    window = QMainWindow()
    main_widget = QWidget()
    qtbot.addWidget(window)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)
    original_set_parent = QWidget.setParent

    def fail_install_event_filter(*_args, **_kwargs):
        raise RuntimeError("resize filter unavailable")

    def fail_main_widget_restore(self, parent=None, *args, **kwargs):
        if self is main_widget and parent is None:
            raise RuntimeError("main widget restore unavailable")
        original_set_parent(self, parent, *args, **kwargs)

    monkeypatch.setattr(QWidget, "installEventFilter", fail_install_event_filter)
    monkeypatch.setattr(QWidget, "setParent", fail_main_widget_restore)

    with caplog.at_level(logging.WARNING):
        with pytest.raises(RuntimeError, match="resize filter unavailable"):
            controller.create_overlay(window, main_widget, qapp)

    retained_container = main_widget.parentWidget()
    assert retained_container is not None
    assert retained_container.parentWidget() is window
    assert window.centralWidget() is None
    assert "Unable to restore main widget parent" in caplog.text
    assert "Retaining incomplete splash container" in caplog.text
    with qtbot.waitSignal(widget.destroyed, timeout=2000):
        qapp.processEvents()


def test_splash_cleanup_failure_should_be_logged_without_removing_main_widget(
    qtbot, monkeypatch, caplog
):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    window = QMainWindow()
    main_widget = QWidget()
    qtbot.addWidget(window)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)
    container = controller.create_overlay(window, main_widget, qapp)

    def fail_set_parent(*_args, **_kwargs):
        raise RuntimeError("detach unavailable")

    monkeypatch.setattr(AppLoadingWidget, "setParent", fail_set_parent)

    with caplog.at_level(logging.WARNING):
        with qtbot.waitSignal(widget.destroyed, timeout=2000):
            controller.remove(container, qapp, duration=0)

    assert "detach splash overlay" in caplog.text
    assert window.centralWidget() is container
    assert main_widget.parentWidget() is container


def test_repeated_splash_removal_should_schedule_cleanup_only_once(qtbot):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)

    with qtbot.waitSignal(widget.destroyed, timeout=2000):
        controller.remove(None, qapp, duration=0)
        controller.remove(None, qapp, duration=0)


def test_window_shutdown_should_hide_overlay_without_removing_main_widget(qtbot):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    window = QMainWindow()
    main_widget = QWidget()
    qtbot.addWidget(window)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)
    container = controller.create_overlay(window, main_widget, qapp)
    window.show()
    qtbot.waitUntil(widget.isVisible)

    window.close()

    assert not widget.isVisible()
    assert window.centralWidget() is container
    assert main_widget.parentWidget() is container
    with qtbot.waitSignal(widget.destroyed, timeout=2000):
        controller.remove(container, qapp, duration=0)


def test_fade_setup_failure_should_log_and_delete_splash(qtbot, monkeypatch, caplog):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)

    def fail_animation(*_args, **_kwargs):
        raise RuntimeError("animation unavailable")

    monkeypatch.setattr(app_loading, "QPropertyAnimation", fail_animation)

    with caplog.at_level(logging.WARNING):
        with qtbot.waitSignal(widget.destroyed, timeout=2000):
            controller.remove(None, qapp, duration=0)

    assert "fade" in caplog.text


def test_fade_start_failure_should_log_and_delete_splash(qtbot, monkeypatch, caplog):
    qapp_instance = QApplication.instance()
    assert qapp_instance is not None
    qapp = cast(QApplication, qapp_instance)
    widget = AppLoadingWidget()
    controller = AppLoadingController(widget)
    animation = MagicMock()
    animation.start.side_effect = RuntimeError("animation start unavailable")
    monkeypatch.setattr(app_loading, "QPropertyAnimation", lambda *_args: animation)
    monkeypatch.setattr(
        app_loading.QTimer,
        "singleShot",
        lambda *_args: _args[-1](),
    )

    with caplog.at_level(logging.WARNING):
        with qtbot.waitSignal(widget.destroyed, timeout=2000):
            controller.remove(None, qapp, duration=0)

    assert "Unable to start splash fade" in caplog.text
