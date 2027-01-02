from __future__ import annotations

import json

from MyVideoExplorer.settings.settings_export_worker import SettingsExportWorker


def test_competing_exports_should_publish_one_complete_snapshot(qtbot, tmp_path):
    destination = tmp_path / "settings.json"
    first_data = {"owner": "first", "payload": "a" * 500_000}
    second_data = {"owner": "second", "payload": "b" * 500_000}
    workers = [
        SettingsExportWorker(first_data, destination),
        SettingsExportWorker(second_data, destination),
    ]

    for worker in workers:
        worker.start()
    qtbot.waitUntil(lambda: all(not worker.isRunning() for worker in workers))
    for worker in workers:
        worker.wait()

    result = json.loads(destination.read_text(encoding="utf-8"))
    assert result in (first_data, second_data)
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(tmp_path.glob(".*.tmp")) == []
