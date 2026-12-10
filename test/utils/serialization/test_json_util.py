from __future__ import annotations

import json
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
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

    def test_backup_file(self, tmp_path, json_util):
        file_path = tmp_path / "settings_ui.json"
        file_path.write_text("content")

        json_util.backup_file(file_path, max_backups=2)

        backups = list((tmp_path / "backups").glob("settings_ui_*.json"))
        assert len(backups) == 1
        assert backups[0].read_text() == "content"

    def test_backup_file_rotation(self, tmp_path, json_util):
        file_path = tmp_path / "settings_ui.json"
        file_path.write_text("content")

        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        # Create manual old backups
        (backup_dir / "settings_ui_2026-04-01.json").write_text("old1")
        (backup_dir / "settings_ui_2026-04-02.json").write_text("old2")
        (backup_dir / "settings_ui_2026-04-03.json").write_text("old3")

        json_util.backup_file(file_path, max_backups=2)

        backups = sorted(backup_dir.glob("settings_ui_*.json"), reverse=True)
        # Today's backup + 1 old backup (rotation should keep most recent by name)
        assert len(backups) == 2

    def test_backup_file_no_change(self, tmp_path, json_util, monkeypatch):
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "true")
        file_path = tmp_path / "settings_ui.json"
        content = "content"
        file_path.write_text(content)

        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        # Create a backup with same content (from "yesterday")
        yesterday = datetime.now(UTC) - timedelta(days=1)
        yesterday_str = yesterday.strftime("%Y-%m-%d")
        backup_path = backup_dir / f"settings_ui_{yesterday_str}.json"
        backup_path.write_text(content)

        json_util.backup_file(file_path)

        # Should still have only 1 backup (the old one)
        backups = list(backup_dir.glob("settings_ui_*.json"))
        assert len(backups) == 1
        assert yesterday_str in backups[0].name

    def test_backup_file_with_change(self, tmp_path, json_util, monkeypatch):
        monkeypatch.setenv("PYTEST_CURRENT_TEST", "true")
        file_path = tmp_path / "settings_ui.json"
        content = "new content"
        file_path.write_text(content)

        backup_dir = tmp_path / "backups"
        backup_dir.mkdir()

        # Create a backup with different content
        (backup_dir / "settings_ui_2026-04-01.json").write_text("old content")

        json_util.backup_file(file_path)

        # Should have 2 backups now
        backups = list(backup_dir.glob("settings_ui_*.json"))
        assert len(backups) == 2

        today_str = datetime.now(UTC).astimezone().strftime("%Y-%m-%d")
        today_backup = backup_dir / f"settings_ui_{today_str}.json"
        assert today_backup.exists()
        assert today_backup.read_text() == content

    def test_backup_file_should_preserve_multiple_same_day_versions(
        self, tmp_path, json_util
    ):
        file_path = tmp_path / "settings_ui.json"
        file_path.write_text("first", encoding="utf-8")
        json_util.backup_file(file_path)
        file_path.write_text("second", encoding="utf-8")

        json_util.backup_file(file_path)

        backups = list((tmp_path / "backups").glob("settings_ui_*.json"))
        assert {backup.read_text(encoding="utf-8") for backup in backups} == {
            "first",
            "second",
        }
