from __future__ import annotations

import threading
from typing import cast

from MyVideoExplorer.db.filters.db_filters import DbFilters
from MyVideoExplorer.settings.filters.export_filter_item import ExportFilterItem
from MyVideoExplorer.settings.filters.filter_export_payload import FilterExportPayload
from MyVideoExplorer.settings.filters.settings_filter_import_worker import (
    SettingsFilterImportWorker,
)


def test_filter_import_worker_cancels_between_commits(qtbot):
    main_thread = threading.get_ident()
    first_started = threading.Event()
    release_first = threading.Event()

    class _Store:
        def __init__(self):
            self.saved_names: list[str] = []
            self.write_threads: list[int] = []

        @staticmethod
        def list_groups():
            return []

        @staticmethod
        def resolve_manual_items(items):
            return items

        def save_filter(self, name, *_args, **_kwargs):
            self.write_threads.append(threading.get_ident())
            if not self.saved_names:
                first_started.set()
                release_first.wait(timeout=2)
            self.saved_names.append(name)

        def list_filters(self):
            return [{"name": name} for name in self.saved_names]

    store = _Store()
    payload = FilterExportPayload(
        app_version="1.0",
        groups=[],
        filters=[
            ExportFilterItem(name=name, filters=[], sort_option="default")
            for name in ("First", "Second")
        ],
    )
    worker = SettingsFilterImportWorker(cast(DbFilters, store), payload)

    with qtbot.waitSignal(worker.completed, timeout=2000) as blocker:
        worker.start()
        assert first_started.wait(timeout=1)
        worker.requestInterruption()
        release_first.set()

    result = blocker.args[0]
    assert result.cancelled
    assert result.imported_filters == 1
    assert result.failures == ()
    assert store.saved_names == ["First"]
    assert store.write_threads and store.write_threads[0] != main_thread
