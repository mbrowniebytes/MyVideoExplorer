from __future__ import annotations

import gc
import threading
import weakref
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QWidget

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings import settings_worker_lifecycle
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    interrupt_background_workers,
    retain_background_worker,
)


class _HeldWorker(QThread):
    def __init__(self, release: threading.Event) -> None:
        super().__init__()
        self.started_event = threading.Event()
        self.release = release

    def run(self) -> None:
        self.started_event.set()
        self.release.wait(timeout=5)


def test_running_worker_should_survive_owner_destruction(qtbot):
    release = threading.Event()
    owner = QWidget()
    worker = _HeldWorker(release)
    worker.setParent(owner)
    reference = weakref.ref(worker)
    retain_background_worker(worker)

    worker.start()
    qtbot.waitUntil(worker.started_event.is_set)
    assert worker.parent() is None
    assert worker in settings_worker_lifecycle._ACTIVE_WORKERS

    owner.deleteLater()
    del worker
    gc.collect()
    assert reference() is not None

    release.set()
    qtbot.waitUntil(lambda: reference() is None)


def test_settings_close_should_interrupt_retained_worker(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.DEFAULT_FILTER_DB_PATH",
        tmp_path / "filter_catalog.db",
    )
    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            settings = Settings(MagicMock(), MagicMock(), LangEn())
    qtbot.addWidget(settings)
    settings.show()
    worker = _InterruptibleWorker()
    worker.setParent(settings)
    retain_background_worker(worker)
    worker.start()
    qtbot.waitUntil(worker.started_event.is_set)

    settings.close()
    qtbot.waitUntil(worker.interruption_seen.is_set)
    worker.wait()
    qtbot.waitUntil(lambda: worker not in settings_worker_lifecycle._ACTIVE_WORKERS)

    assert worker.parent() is None
    assert worker not in settings_worker_lifecycle._ACTIVE_WORKERS


class _InterruptibleWorker(QThread):
    def __init__(self) -> None:
        super().__init__()
        self.started_event = threading.Event()
        self.interruption_seen = threading.Event()

    def run(self) -> None:
        self.started_event.set()
        while not self.isInterruptionRequested():
            self.msleep(5)
        self.interruption_seen.set()


def test_interrupt_should_wait_for_running_worker(qtbot):
    release = threading.Event()
    worker = _HeldWorker(release)
    retain_background_worker(worker)
    worker.start()
    qtbot.waitUntil(worker.started_event.is_set)

    overdue = interrupt_background_workers(timeout_ms=50)

    assert overdue == (worker,)
    assert worker.isRunning()

    release.set()
    qtbot.waitUntil(lambda: not worker.isRunning())
    qtbot.waitUntil(lambda: worker not in settings_worker_lifecycle._ACTIVE_WORKERS)
