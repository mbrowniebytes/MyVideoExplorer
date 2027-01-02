from __future__ import annotations

import json
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.utils.serialization.json_util import JsonUtil


class TestJsonUtil:
    @pytest.fixture
    def mock_log_util(self):
        return MagicMock()

    @pytest.fixture
    def json_util(self, mock_log_util):
        return JsonUtil(log_util=mock_log_util)

    def test_ensure_defaults(self, tmp_path, json_util):
        cfg_dir = tmp_path / "cfg"
        defaults_file = cfg_dir / "defaults_ui.json"
        default_data = {"font_size": 18}

        json_util.ensure_defaults(cfg_dir, defaults_file, default_data)

        assert cfg_dir.exists()
        assert defaults_file.exists()
        with defaults_file.open(encoding="utf-8") as f:
            data = json.load(f)
        assert data == default_data

    def test_load_json(self, tmp_path, json_util):
        file_path = tmp_path / "test.json"
        test_data = {"a": 1}
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(test_data, f)

        loaded_data = json_util.load_json(file_path)
        assert loaded_data == test_data

    def test_load_json_value_should_accept_root_arrays(self, tmp_path, json_util):
        file_path = tmp_path / "playlists.json"
        file_path.write_text('[{"name":"Favorites"}]', encoding="utf-8")

        assert json_util.load_json_value(file_path) == [{"name": "Favorites"}]

    def test_load_json_non_existent(self, tmp_path, json_util, mock_log_util):
        file_path = tmp_path / "non_existent.json"
        loaded_data = json_util.load_json(file_path)
        assert loaded_data == {}
        mock_log_util.error.assert_not_called()

    def test_load_json_corrupted(self, tmp_path, json_util, mock_log_util):
        file_path = tmp_path / "corrupted.json"
        file_path.write_text("{invalid json", encoding="utf-8")
        loaded_data = json_util.load_json(file_path)
        assert loaded_data == {}
        mock_log_util.error.assert_called_once()

    def test_save_json(self, tmp_path, json_util):
        file_path = tmp_path / "subdir" / "test.json"
        test_data = {"b": 2}

        json_util.save_json(file_path, test_data)

        assert file_path.exists()
        with file_path.open(encoding="utf-8") as f:
            data = json.load(f)
        assert data == test_data

    def test_save_json_uses_atomic_replace(self, tmp_path, json_util, monkeypatch):
        file_path = tmp_path / "settings_ui.json"
        calls = []

        def fake_replace(src, dst):
            calls.append((src, dst))
            Path(dst).write_text(
                Path(src).read_text(encoding="utf-8"), encoding="utf-8"
            )

        monkeypatch.setattr(os, "replace", fake_replace)

        json_util.save_json(file_path, {"font_size": 21})

        assert len(calls) == 1
        assert Path(calls[0][1]) == file_path
        assert json.loads(file_path.read_text(encoding="utf-8")) == {"font_size": 21}

    def test_save_json_should_raise_when_atomic_replace_fails(
        self, tmp_path, json_util, monkeypatch
    ):
        file_path = tmp_path / "settings.json"

        def fail_replace(_source, _destination):
            raise OSError("read-only destination")

        monkeypatch.setattr(Path, "replace", fail_replace)

        with pytest.raises(OSError, match="read-only destination"):
            json_util.save_json(file_path, {"value": 1})
        assert list(tmp_path.glob(".settings.json.*.tmp")) == []

    def test_concurrent_json_saves_should_use_independent_staging_files(
        self, tmp_path, json_util, monkeypatch
    ):
        file_path = tmp_path / "settings.json"
        write_barrier = threading.Barrier(2)
        original_named_temporary_file = tempfile.NamedTemporaryFile
        staged_paths = []

        def synchronized_temp_file(*args, **kwargs):
            temp_file = original_named_temporary_file(*args, **kwargs)
            staged_paths.append(Path(temp_file.name))
            write_barrier.wait(timeout=5)
            return temp_file

        monkeypatch.setattr(
            "MyVideoExplorer.utils.serialization.json_util.tempfile.NamedTemporaryFile",
            synchronized_temp_file,
        )
        values = [
            {"writer": 1, "payload": "a" * 10000},
            {"writer": 2, "payload": "b" * 10000},
        ]

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(json_util.save_json, file_path, value)
                for value in values
            ]
            for future in futures:
                future.result(timeout=10)

        assert json.loads(file_path.read_text(encoding="utf-8")) in values
        assert len(set(staged_paths)) == 2
        assert list(tmp_path.glob(".settings.json.*.tmp")) == []

    def test_backup_file_should_create_backup_and_rotate_to_max(
        self, tmp_path, json_util
    ):
        file_path = tmp_path / "settings_ui.json"
        file_path.write_text("content")

        json_util.backup_file(file_path, max_backups=2)

        backups = list((tmp_path / "backups").glob("settings_ui_*.json"))
        assert len(backups) == 1
        assert backups[0].read_text() == "content"

        # Simulate older backups; rotation keeps only the max_backups newest.
        backup_dir = tmp_path / "backups"
        for name, text in [
            ("settings_ui_2026-04-01.json", "old1"),
            ("settings_ui_2026-04-02.json", "old2"),
            ("settings_ui_2026-04-03.json", "old3"),
        ]:
            (backup_dir / name).write_text(text)

        json_util.backup_file(file_path, max_backups=2)

        assert len(list(backup_dir.glob("settings_ui_*.json"))) == 2

    def test_backup_file_should_skip_unchanged_content_and_preserve_same_day_versions(
        self, tmp_path, json_util
    ):
        file_path = tmp_path / "settings_ui.json"
        file_path.write_text("content")

        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        # A backup with identical content blocks a new backup regardless of date.
        (backup_dir / "settings_ui_2026-04-01.json").write_text("content")

        json_util.backup_file(file_path)

        backups = list(backup_dir.glob("settings_ui_*.json"))
        assert len(backups) == 1
        assert "2026-04-01" in backups[0].name

        # Changed content adds a new same-day backup beside the old one.
        file_path.write_text("new content")
        json_util.backup_file(file_path)

        backups = list(backup_dir.glob("settings_ui_*.json"))
        assert len(backups) == 2
        today_str = datetime.now(UTC).astimezone().strftime("%Y-%m-%d")
        today_backup = backup_dir / f"settings_ui_{today_str}.json"
        assert today_backup.exists()
        assert today_backup.read_text() == "new content"

        # Further same-day changes are preserved as numbered versions.
        file_path.write_text("second")
        json_util.backup_file(file_path)

        backups = list(backup_dir.glob("settings_ui_*.json"))
        assert {backup.read_text(encoding="utf-8") for backup in backups} == {
            "content",
            "new content",
            "second",
        }
