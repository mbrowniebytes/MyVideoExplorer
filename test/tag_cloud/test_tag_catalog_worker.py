from __future__ import annotations

import threading
import time
from typing import cast
from unittest.mock import MagicMock

from PySide6.QtCore import QObject, QTimer, Signal

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.tag_cloud.tag_catalog_controller import TagCatalogController
from MyVideoExplorer.tag_cloud.tag_catalog_operation import TagCatalogOperation
from MyVideoExplorer.tag_cloud.tag_cloud_settings import TagCloudSettings


def test_tag_catalog_mutation_runs_off_thread_without_publishing_settings_state(
    qtbot,
):
    main_thread = threading.get_ident()
    write_threads: list[int] = []
    tags = [{"tag": "Old", "color": "#808080"}]
    store = MagicMock(spec=DbTags)

    def rename_tag(old_tag, new_tag, color, *, publish_state):
        write_threads.append(threading.get_ident())
        assert publish_state is False
        assert old_tag == "Old"
        tags[:] = [{"tag": new_tag, "color": color}]
        return True

    store.update_catalog_tag.side_effect = rename_tag
    store.list_tags.side_effect = lambda: [dict(tag) for tag in tags]
    store.get_tag_counts.return_value = {"new": 4}
    controller = TagCatalogController(cast(DbTags, store))

    with qtbot.waitSignal(controller.result_ready, timeout=1000) as blocker:
        generation = controller.rename_tag("Old", "New", "#abcdef")

    result = blocker.args[0]
    assert result.request.generation == generation
    assert result.request.operation is TagCatalogOperation.RENAME
    assert result.saved is True
    assert result.tags == (("New", "#abcdef"),)
    assert result.counts == (("new", 4),)
    assert write_threads and write_threads[0] != main_thread
    store.update_catalog_tag.assert_called_once_with(
        "Old", "New", "#abcdef", publish_state=False
    )


def test_settings_tag_catalog_reads_and_rename_keep_the_gui_responsive(qtbot):
    main_thread = threading.get_ident()
    load_started = threading.Event()
    load_finished = threading.Event()
    mutation_started = threading.Event()
    mutation_finished = threading.Event()
    worker_threads: list[int] = []

    class _State(QObject):
        tags_changed = Signal()
        tag_counts_changed = Signal()

        def __init__(self):
            super().__init__()
            self.tags = [{"tag": "Old", "color": "#808080"}]
            self.publish_thread: int | None = None

        def set_tags(self, tags):
            self.publish_thread = threading.get_ident()
            self.tags = tags
            self.tags_changed.emit()

    class _Store:
        def __init__(self):
            self.tags = [{"tag": "Old", "color": "#808080"}]
            self.count_calls = 0

        def list_tags(self):
            return [dict(tag) for tag in self.tags]

        def get_tag_counts(self):
            worker_threads.append(threading.get_ident())
            self.count_calls += 1
            if self.count_calls == 1:
                load_started.set()
                time.sleep(0.15)
                load_finished.set()
            return {self.tags[0]["tag"].casefold(): 4}

        def update_catalog_tag(self, old_tag, new_tag, color, *, publish_state):
            worker_threads.append(threading.get_ident())
            assert publish_state is False
            mutation_started.set()
            time.sleep(0.15)
            self.tags[:] = [{"tag": new_tag, "color": color}]
            mutation_finished.set()
            return old_tag == "Old"

    state = _State()
    store = _Store()
    widget = TagCloudSettings(cast(SettingsState, state), cast(DbTags, store))
    qtbot.addWidget(widget)
    heartbeat: list[bool] = []
    timer = QTimer(widget)
    timer.timeout.connect(lambda: heartbeat.append(True))
    timer.start(5)

    assert load_started.wait(timeout=1)
    assert not load_finished.is_set()
    qtbot.waitUntil(lambda: widget._tag_counts == {"old": 4}, timeout=1000)
    widget._on_tag_edited("Old", {"tag": "New", "color": "#abcdef"})

    assert mutation_started.wait(timeout=1)
    assert not mutation_finished.is_set()
    qtbot.waitUntil(
        lambda: state.tags == [{"tag": "New", "color": "#abcdef"}], timeout=1000
    )

    assert heartbeat
    assert worker_threads and all(thread != main_thread for thread in worker_threads)
    assert state.publish_thread == main_thread
    assert widget._tag_counts == {"new": 4}
