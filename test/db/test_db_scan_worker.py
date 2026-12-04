from __future__ import annotations

import datetime as dt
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
