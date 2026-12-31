from __future__ import annotations

import threading

from MyVideoExplorer.settings.media.settings_media_stats_worker import (
    SettingsMediaStatsWorker,
)


def test_media_stats_worker_should_query_database_off_gui_thread(qtbot, monkeypatch):
    query_threads: list[int] = []

    class _StatsReader:
        def __init__(self, _db_path: str) -> None:
            pass

        def get_stats(self, _media_path: str) -> None:
            query_threads.append(threading.get_ident())

    monkeypatch.setattr(
        "MyVideoExplorer.settings.media.settings_media_stats_worker.DbScanUtil",
        _StatsReader,
    )
    worker = SettingsMediaStatsWorker("media.db", "D:/media", generation=3)
    results = []
    worker.completed.connect(
        lambda generation, stats: results.append((generation, stats))
    )
    gui_thread = threading.get_ident()

    with qtbot.waitSignal(worker.completed, timeout=5000):
        worker.start()
    worker.wait()

    assert results == [(3, None)]
    assert query_threads and query_threads[0] != gui_thread
