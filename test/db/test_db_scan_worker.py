from __future__ import annotations

import datetime as dt
from pathlib import Path
from unittest.mock import MagicMock, patch

import duckdb
import pytest

from MyVideoExplorer.db.db_scan_worker import ScanWorker
from MyVideoExplorer.lang.lang_loader import LangLoader
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils


class TestScanWorker:
    @pytest.fixture
    def mock_file_util(self):
        result = MagicMock(spec=FileUtil)
        result.path_utils = FileUtils()
        return result

    @pytest.fixture
    def mock_nfo_util(self):
        return MagicMock()

    @pytest.fixture
    def folder_config(self):
        return {"label": "Test", "path": "D:/TestVideos"}

    def test_run(
        self,
        tmp_path,
        monkeypatch,
        mock_file_util,
        mock_nfo_util,
    ):
        media = tmp_path / "media"
        media.mkdir()
        subdir = media / "subdir"
        subdir.mkdir()
        first = media / "video1.mp4"
        second = subdir / "video2.mkv"
        for path in (first, second, media / "movie.nfo"):
            path.touch()
        mock_file_util.find_nfo_in_list.return_value = (media / "movie.nfo").as_posix()
        mock_nfo_util.parse_nfo_file.return_value = {"title": "Test Movie"}
        worker = ScanWorker(
            {"label": "Test", "path": str(media)}, mock_file_util, mock_nfo_util
        )
        errors = MagicMock()
        stages = []
        worker.error.connect(errors)
        worker.progress_stage.connect(stages.append)
        monkeypatch.setattr(worker, "_backup_db", MagicMock())
        mock_db_util = MagicMock()
        monkeypatch.setattr(
            "MyVideoExplorer.db.db_scan_worker.DbScanUtil",
            MagicMock(return_value=mock_db_util),
        )
        worker.run()
        errors.assert_not_called()
        lang = LangLoader.get_lang()
        assert stages == [
            lang.scan_progress["scanning_media_subfolders"],
            lang.scan_progress["saving_media_data"],
        ]
        mock_db_util.save_media.assert_called_once()
        mock_db_util.save_stats.assert_not_called()
        saved_media = mock_db_util.save_media.call_args[0][0]
        assert {item["file_path"] for item in saved_media} == {
            first.as_posix(),
            second.as_posix(),
        }
        assert all(item["metadata"] == {"title": "Test Movie"} for item in saved_media)
        saved_stats = mock_db_util.save_media.call_args.kwargs["stats"]
        assert saved_stats["videos_count"] == 2

    def test_new_only_should_skip_known_paths_before_parsing_nfo(
        self, tmp_path, mock_file_util, mock_nfo_util, monkeypatch
    ):
        media = tmp_path / "media"
        known_folder = media / "known"
        new_folder = media / "new"
        known_folder.mkdir(parents=True)
        new_folder.mkdir()
        known_video = known_folder / "known.mp4"
        known_video.touch()
        (known_folder / "known.nfo").touch()
        new_video = new_folder / "new.mp4"
        new_video.touch()
        new_nfo = new_folder / "new.nfo"
        new_nfo.touch()
        database_path = tmp_path / "media.db"
        database_path.touch()
        mock_file_util.find_nfo_in_list.side_effect = lambda root, files: str(
            Path(root) / next(name for name in files if name.endswith(".nfo"))
        )
        mock_nfo_util.parse_nfo_file.return_value = {"plot": "New"}
        mock_db_util = MagicMock()
        known_path = mock_file_util.path_utils.normalize_path(str(known_video))
        mock_db_util.get_media_file_paths.return_value = {known_path}
        monkeypatch.setattr(
            "MyVideoExplorer.db.db_scan_worker.DbScanUtil",
            MagicMock(return_value=mock_db_util),
        )

        worker = ScanWorker(
            {"label": "Test", "path": str(media)},
            mock_file_util,
            mock_nfo_util,
            scan_new_only=True,
        )
        worker._get_db_path = lambda: str(database_path)
        worker._backup_db = MagicMock()
        errors = MagicMock()
        worker.error.connect(errors)

        worker.run()

        errors.assert_not_called()
        mock_db_util.get_media_file_paths.assert_called_once_with(
            mock_file_util.path_utils.normalize_path(str(media))
        )
        mock_nfo_util.parse_nfo_file.assert_called_once_with(str(new_nfo))
        saved_records = mock_db_util.save_media.call_args.args[0]
        assert [record["file_path"] for record in saved_records] == [
            mock_file_util.path_utils.normalize_path(str(new_video))
        ]
        discovered_paths = mock_db_util.save_media.call_args.kwargs[
            "discovered_file_paths"
        ]
        assert set(discovered_paths) == {
            known_path,
            mock_file_util.path_utils.normalize_path(str(new_video)),
        }

    @patch("MyVideoExplorer.db.db_scan_worker.DbScanUtil")
    def test_run_stops_when_interruption_is_requested(
        self,
        mock_db_util_class,
        tmp_path,
        mock_file_util,
        mock_nfo_util,
        monkeypatch,
    ):
        media_folder = tmp_path / "media"
        media_folder.mkdir()
        worker = ScanWorker(
            {"label": "Test", "path": str(media_folder)},
            mock_file_util,
            mock_nfo_util,
        )
        completed = MagicMock()
        cancelled = MagicMock()
        worker.scan_completed.connect(completed)
        worker.cancelled.connect(cancelled)
        monkeypatch.setattr(ScanWorker, "isInterruptionRequested", lambda _worker: True)

        worker.run()

        mock_db_util_class.assert_not_called()
        completed.assert_called_once_with()
        cancelled.assert_called_once_with()

    @patch("MyVideoExplorer.db.db_scan_worker.DbScanUtil")
    @patch("os.path.exists")
    @patch("os.remove")
    @patch("os.walk")
    @patch("os.path.isdir", return_value=True)
    def test_run_does_not_replace_db(
        self,
        mock_isdir,
        mock_walk,
        mock_remove,
        mock_exists,
        mock_db_util_class,
        folder_config,
        mock_file_util,
        mock_nfo_util,
    ):
        mock_exists.return_value = True

        worker = ScanWorker(folder_config, mock_file_util, mock_nfo_util)
        worker.run()

        assert not mock_remove.called

    def test_backup_db(self, tmp_path, folder_config, mock_file_util, mock_nfo_util):
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        db_file = db_dir / "Test.db"
        with duckdb.connect(str(db_file)) as con:
            con.execute("CREATE TABLE fixture_data (value TEXT)")
            con.execute("INSERT INTO fixture_data VALUES ('dummy db content')")

        worker = ScanWorker(folder_config, mock_file_util, mock_nfo_util)

        # Call _backup_db
        worker._backup_db(str(db_file))

        # Assert backup created
        today_str = dt.datetime.now(dt.UTC).astimezone().strftime("%Y-%m-%d")
        backup_file = db_dir / "backups" / f"Test_{today_str}.db"
        assert backup_file.exists()
        with duckdb.connect(str(backup_file), read_only=True) as con:
            assert con.execute("SELECT value FROM fixture_data").fetchone() == (
                "dummy db content",
            )

    def test_backup_db_rotation(
        self, tmp_path, folder_config, mock_file_util, mock_nfo_util
    ):
        import time

        db_dir = tmp_path / "db"
        db_dir.mkdir()
        db_file = db_dir / "Test.db"
        with duckdb.connect(str(db_file)) as con:
            con.execute("CREATE TABLE fixture_data (value TEXT)")

        worker = ScanWorker(folder_config, mock_file_util, mock_nfo_util)

        backup_dir = db_dir / "backups"
        backup_dir.mkdir()

        # Create 6 old backups manually
        for i in range(6):
            backup_file = backup_dir / f"Test_2020-01-0{i + 1}.db"
            backup_file.write_text("old")
            time.sleep(0.1)

        # Call _backup_db
        worker._backup_db(str(db_file))

        # Assert total backups = 5 (the latest 5, including the one we just created for today)
        all_backups = list(backup_dir.glob("Test_*.db"))
        assert len(all_backups) == 5

        # The oldest one (Test_2020-01-01.db) should be gone
        assert not (backup_dir / "Test_2020-01-01.db").exists()

    def test_run_unreadable_subfolder_should_not_publish_scan(
        self, tmp_path, monkeypatch
    ):
        media = tmp_path / "media"
        media.mkdir()
        file_util = MagicMock()
        file_util.path_utils = FileUtils()
        worker = ScanWorker(
            {"label": "Test", "path": str(media)}, file_util, MagicMock()
        )
        errors = MagicMock()
        worker.error.connect(errors)
        db_util = MagicMock()
        monkeypatch.setattr("MyVideoExplorer.db.db_scan_worker.DbScanUtil", db_util)
        monkeypatch.setattr(worker, "_backup_db", MagicMock())

        def walk_with_error(_path, onerror=None):
            if onerror is not None:
                onerror(PermissionError("Cannot read subfolder"))
            return iter(())

        monkeypatch.setattr(
            "MyVideoExplorer.db.db_scan_worker.os.walk", walk_with_error
        )
        worker.run()

        db_util.assert_not_called()
        errors.assert_called_once()
