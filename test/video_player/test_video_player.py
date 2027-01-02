from __future__ import annotations

import asyncio
import stat
import threading
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock, patch

import pytest

from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.video_player import video_finder as video_finder_module
from MyVideoExplorer.video_player.launch_outcome import LaunchOutcome
from MyVideoExplorer.video_player.recursive_discovery_result import (
    RecursiveDiscoveryResult,
)
from MyVideoExplorer.video_player.video_player import VideoPlayer


class TestVideoPlayer:
    @pytest.fixture
    def video_player(self):
        file_util = MagicMock(spec=FileUtil)
        mock_log = MagicMock()
        return VideoPlayer(file_util, mock_log)

    def test_find_videos_in_folder_uses_natural_order_and_does_not_recurse(
        self, video_player, tmp_path
    ):
        (tmp_path / "Episode 10.mkv").touch()
        (tmp_path / "Episode 2.mp4").touch()
        (tmp_path / "featurette.avi").touch()
        subfolder = tmp_path / "extras"
        subfolder.mkdir()
        (subfolder / "Episode 1.mkv").touch()

        assert video_player.video_finder.find_videos_in_folder(str(tmp_path)) == [
            (tmp_path / "Episode 2.mp4").as_posix(),
            (tmp_path / "Episode 10.mkv").as_posix(),
            (tmp_path / "featurette.avi").as_posix(),
        ]

    def test_find_videos_in_folder_when_directory_is_empty_should_return_empty_list(
        self, video_player, tmp_path
    ):
        assert video_player.video_finder.find_videos_in_folder(str(tmp_path)) == []

    def test_find_videos_in_folder_when_directory_is_missing_should_raise_error(
        self, video_player, tmp_path
    ):
        with pytest.raises(FileNotFoundError):
            video_player.video_finder.find_videos_in_folder(str(tmp_path / "missing"))

    def test_find_videos_in_folder_when_listing_fails_should_raise_error(
        self, video_player, tmp_path, monkeypatch
    ):
        def fail_iterdir(_folder):
            raise PermissionError("access denied")

        monkeypatch.setattr(Path, "iterdir", fail_iterdir)

        with pytest.raises(PermissionError, match="access denied"):
            video_player.video_finder.find_videos_in_folder(str(tmp_path))

    def test_recursive_discovery_should_report_partial_after_traversal_error(
        self, video_player, tmp_path, monkeypatch
    ):
        first_video = tmp_path / "Episode 1.mkv"
        first_video.touch()
        nested_directory = tmp_path / "restricted"
        video_entry = MagicMock()
        video_entry.path = str(first_video)
        video_entry.name = first_video.name
        video_entry.stat.return_value.st_mode = stat.S_IFREG
        nested_entry = MagicMock()
        nested_entry.path = str(nested_directory)
        nested_entry.name = nested_directory.name
        nested_entry.stat.return_value.st_mode = stat.S_IFDIR

        def interrupted_scandir(folder):
            if Path(folder) == tmp_path:
                return nullcontext([video_entry, nested_entry])
            raise OSError("access denied")

        monkeypatch.setattr(
            video_finder_module,
            "os",
            SimpleNamespace(scandir=interrupted_scandir),
            raising=False,
        )
        result = video_player.video_finder.find_videos_in_folder_recursive(
            str(tmp_path)
        )

        assert result.status == "partial"
        assert result.videos == (first_video.as_posix(),)
        assert result.error == "access denied"

    def test_associated_video_should_reject_missing_explicit_file(
        self, video_player, tmp_path
    ):
        missing_video = tmp_path / "missing.mkv"

        assert (
            video_player.video_finder.find_associated_video(str(missing_video)) is None
        )

    def test_associated_folder_video_should_use_natural_order(
        self, video_player, tmp_path
    ):
        episode_ten = tmp_path / "Episode 10.mkv"
        episode_two = tmp_path / "Episode 2.mkv"
        episode_ten.touch()
        episode_two.touch()

        assert video_player.video_finder.find_associated_video(str(tmp_path)) == (
            episode_two.as_posix()
        )

    def test_associated_video_when_folder_stat_fails_should_raise_error(
        self, video_player, tmp_path, monkeypatch
    ):
        original_stat = Path.stat

        def fail_folder_stat(path, *args, **kwargs):
            if path == tmp_path:
                raise PermissionError("access denied")
            return original_stat(path, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", fail_folder_stat)

        with pytest.raises(PermissionError, match="access denied"):
            video_player.video_finder.find_associated_video(str(tmp_path))

    def test_associated_image_should_use_documented_extension_priority(
        self, video_player, tmp_path
    ):
        image = tmp_path / "Movie.jpg"
        mp4 = tmp_path / "Movie.mp4"
        mkv = tmp_path / "movie.MKV"
        image.touch()
        mp4.touch()
        mkv.touch()

        assert video_player.video_finder.find_associated_video(str(image)) == (
            mkv.as_posix()
        )

    @pytest.mark.asyncio
    async def test_configured_player_receives_associated_video_and_arguments(
        self, video_player
    ):
        video_player.video_finder.find_associated_video = MagicMock(
            return_value="/media/movie.mp4"
        )
        launch_finished = asyncio.Event()

        async def capture_launch(*_args):
            launch_finished.set()
            return LaunchOutcome(True)

        with patch.object(
            video_player.video_launcher, "play_via_player", new_callable=AsyncMock
        ) as mock_play:
            mock_play.side_effect = capture_launch
            assert video_player.play_video_with_player(
                "/players/custom.exe", "/media/movie.jpg", "--fullscreen"
            )
            await asyncio.wait_for(launch_finished.wait(), timeout=2)

        mock_play.assert_awaited_once_with(
            "/players/custom.exe", "/media/movie.mp4", "--fullscreen"
        )

    @pytest.mark.asyncio
    async def test_folder_player_receives_all_videos_and_records_first(
        self, video_player
    ):
        video_player.video_finder.find_videos_in_folder = MagicMock(
            return_value=["/media/Episode 1.mkv", "/media/Episode 2.mkv"]
        )
        launch_started = MagicMock()
        video_player.video_launch_started.connect(launch_started)
        launch_finished = asyncio.Event()

        async def capture_launch(*_args):
            launch_finished.set()
            return LaunchOutcome(True)

        with patch.object(
            video_player.video_launcher,
            "play_videos_via_player",
            new_callable=AsyncMock,
        ) as mock_play:
            mock_play.side_effect = capture_launch
            assert video_player.play_folder_with_player(
                "/players/vlc.exe", "/media/show", "--fullscreen"
            )
            await asyncio.wait_for(launch_finished.wait(), timeout=2)

        mock_play.assert_awaited_once_with(
            "/players/vlc.exe",
            ["/media/Episode 1.mkv", "/media/Episode 2.mkv"],
            "--fullscreen",
        )
        launch_started.assert_called_once_with("/media/Episode 1.mkv")

    @pytest.mark.asyncio
    async def test_external_folder_playback_queues_all_videos(self, video_player):
        video_player.video_finder.find_videos_in_folder = MagicMock(
            return_value=["/media/Episode 1.mkv", "/media/Episode 2.mkv"]
        )
        launch_finished = asyncio.Event()

        async def capture_launch(*_args):
            launch_finished.set()
            return LaunchOutcome(True)

        with patch.object(
            video_player.video_launcher,
            "play_videos_via_external_app",
            new_callable=AsyncMock,
        ) as mock_play:
            mock_play.side_effect = capture_launch
            assert video_player.play_folder_with_external_app("/media/show")
            await asyncio.wait_for(launch_finished.wait(), timeout=2)

        mock_play.assert_awaited_once_with(
            ["/media/Episode 1.mkv", "/media/Episode 2.mkv"]
        )

    @pytest.mark.asyncio
    async def test_playlist_enqueues_all_recursive_folder_videos_without_duplicates(
        self, video_player
    ):
        videos = [f"/media/Movie {index}.mkv" for index in range(25)]
        video_player.video_finder.find_videos_in_folder_recursive = MagicMock(
            side_effect=[
                RecursiveDiscoveryResult("complete", tuple(videos)),
                RecursiveDiscoveryResult("complete", tuple(videos[10:])),
            ]
        )
        launch_finished = asyncio.Event()

        async def capture_enqueue(*_args):
            launch_finished.set()
            return LaunchOutcome(True)

        with patch.object(
            video_player.video_launcher, "enqueue_via_player", new_callable=AsyncMock
        ) as mock_enqueue:
            mock_enqueue.side_effect = capture_enqueue
            assert video_player.enqueue_playlist_from_folders(
                ["/media", "/media/collection"],
                "/players/vlc.exe",
                "--fullscreen",
            )
            await asyncio.wait_for(launch_finished.wait(), timeout=2)

        video_player.video_finder.find_videos_in_folder_recursive.assert_any_call(
            "/media", ANY
        )
        video_player.video_finder.find_videos_in_folder_recursive.assert_any_call(
            "/media/collection", ANY
        )
        mock_enqueue.assert_awaited_once_with(
            "/players/vlc.exe", videos, "--fullscreen"
        )

    @pytest.mark.asyncio
    async def test_playlist_continues_after_empty_folder_and_scans_subfolders(
        self, video_player, tmp_path
    ):
        empty_folder = tmp_path / "empty"
        empty_folder.mkdir()
        folder_with_subfolder = tmp_path / "collection"
        nested_folder = folder_with_subfolder / "nested"
        nested_folder.mkdir(parents=True)
        first_video = nested_folder / "Movie 1.mkv"
        first_video.touch()
        second_video = nested_folder / "Movie 2.mp4"
        second_video.touch()
        final_folder = tmp_path / "another"
        final_folder.mkdir()
        final_video = final_folder / "Movie 3.avi"
        final_video.touch()
        launch_finished = asyncio.Event()

        async def capture_launch(*_args):
            launch_finished.set()
            return LaunchOutcome(True)

        with patch.object(
            video_player.video_launcher,
            "play_videos_via_external_app",
            new_callable=AsyncMock,
        ) as mock_play:
            mock_play.side_effect = capture_launch
            assert video_player.enqueue_playlist_from_folders(
                [
                    str(empty_folder),
                    str(folder_with_subfolder),
                    str(final_folder),
                ]
            )
            await asyncio.wait_for(launch_finished.wait(), timeout=2)

        mock_play.assert_awaited_once_with(
            [
                first_video.as_posix(),
                second_video.as_posix(),
                final_video.as_posix(),
            ]
        )

    @pytest.mark.asyncio
    async def test_play_video_should_emit_started_only_after_process_creation(
        self, video_player, tmp_path
    ):
        video_file = tmp_path / "movie.mp4"
        image_file = tmp_path / "movie.jpg"
        video_file.touch()
        image_file.touch()
        requested = []
        started = asyncio.Event()
        signal_order = []
        video_player.video_launch_requested.connect(
            lambda path: (requested.append(path), signal_order.append("requested"))
        )
        video_player.video_launch_started.connect(
            lambda _path: (started.set(), signal_order.append("started"))
        )

        with patch.object(
            video_player.video_launcher, "play_via_external_app", new_callable=AsyncMock
        ) as mock_play:
            mock_play.return_value = LaunchOutcome(True)
            assert video_player.play_video(str(image_file))
            await asyncio.wait_for(started.wait(), timeout=2)

        mock_play.assert_awaited_once_with(video_file.as_posix())
        assert requested == [str(image_file)]
        assert signal_order == ["requested", "started"]

    @pytest.mark.asyncio
    async def test_play_video_should_emit_failure_when_associated_video_is_missing(
        self, video_player, tmp_path
    ):
        image_file = tmp_path / "movie.jpg"
        image_file.touch()
        failed = asyncio.Event()
        failures = []
        video_player.video_launch_failed.connect(
            lambda path, message: (failures.append((path, message)), failed.set())
        )

        with patch.object(
            video_player.video_launcher, "play_via_external_app", new_callable=AsyncMock
        ) as mock_play:
            assert video_player.play_video(str(image_file))
            await asyncio.wait_for(failed.wait(), timeout=2)

        mock_play.assert_not_awaited()
        assert failures[0][0] == str(image_file)

    @pytest.mark.asyncio
    async def test_flat_folder_scan_error_should_emit_error_instead_of_no_video(
        self, video_player, tmp_path, monkeypatch
    ):
        def fail_iterdir(_folder):
            raise PermissionError("access denied")

        monkeypatch.setattr(Path, "iterdir", fail_iterdir)
        failed = asyncio.Event()
        failures = []
        video_player.video_launch_failed.connect(
            lambda path, message: (failures.append((path, message)), failed.set())
        )

        with patch.object(
            video_player.video_launcher,
            "play_videos_via_external_app",
            new_callable=AsyncMock,
        ) as mock_play:
            assert video_player.play_folder_with_external_app(str(tmp_path))
            await asyncio.wait_for(failed.wait(), timeout=2)

        mock_play.assert_not_awaited()
        assert failures == [(str(tmp_path), "access denied")]

    @pytest.mark.asyncio
    async def test_failed_process_creation_should_not_emit_started(
        self, video_player, tmp_path
    ):
        video_file = tmp_path / "movie.mkv"
        video_file.touch()
        requested = MagicMock()
        started = MagicMock()
        failed = asyncio.Event()
        video_player.video_launch_requested.connect(requested)
        video_player.video_launch_started.connect(started)
        video_player.video_launch_failed.connect(lambda _path, _message: failed.set())

        with patch.object(
            video_player.video_launcher, "play_via_external_app", new_callable=AsyncMock
        ) as mock_play:
            mock_play.return_value = LaunchOutcome(False, "executable not found")
            assert video_player.play_video(str(video_file))
            await asyncio.wait_for(failed.wait(), timeout=2)

        requested.assert_called_once_with(str(video_file))
        started.assert_not_called()
        error = mock_play.return_value.error
        assert error is not None
        assert "executable not found" in error

    @pytest.mark.asyncio
    async def test_recursive_discovery_should_not_block_and_should_preserve_folder_order(
        self, video_player
    ):
        first_folder = "/library/first"
        second_folder = "/library/second"
        scan_started = threading.Event()
        release_scan = threading.Event()
        launch_finished = asyncio.Event()
        discovered_paths = []

        def find_videos(folder_path, _cancel_event):
            scan_started.set()
            assert release_scan.wait(timeout=2)
            if folder_path == first_folder:
                return [
                    f"{first_folder}/Episode 2.mkv",
                    f"{first_folder}/Episode 10.mkv",
                ]
            return [
                f"{first_folder}/Episode 2.mkv",
                f"{second_folder}/Episode 1.mkv",
            ]

        video_player.video_finder.find_videos_in_folder_recursive = MagicMock(
            side_effect=find_videos
        )

        async def capture_launch(paths):
            discovered_paths.extend(paths)
            launch_finished.set()
            return LaunchOutcome(True)

        with patch.object(
            video_player.video_launcher, "play_videos_via_external_app", capture_launch
        ):
            assert video_player.enqueue_playlist_from_folders(
                [first_folder, second_folder]
            )
            await asyncio.wait_for(asyncio.to_thread(scan_started.wait), timeout=1)
            await asyncio.sleep(0)
            assert not launch_finished.is_set()
            release_scan.set()
            await asyncio.wait_for(launch_finished.wait(), timeout=2)

        assert discovered_paths == [
            f"{first_folder}/Episode 2.mkv",
            f"{first_folder}/Episode 10.mkv",
            f"{second_folder}/Episode 1.mkv",
        ]

    @pytest.mark.asyncio
    async def test_partial_recursive_discovery_should_not_launch_player(
        self, video_player
    ):
        video_player.video_finder.find_videos_in_folder_recursive = MagicMock(
            return_value=RecursiveDiscoveryResult(
                status="partial",
                videos=("/library/Movie 1.mkv",),
                error="access denied",
            )
        )
        failed = asyncio.Event()
        video_player.video_launch_failed.connect(
            lambda _request, _message: failed.set()
        )

        with patch.object(
            video_player.video_launcher,
            "play_videos_via_external_app",
            new_callable=AsyncMock,
        ) as mock_play:
            assert video_player.enqueue_playlist_from_folders(["/library"])
            await asyncio.wait_for(failed.wait(), timeout=2)
            await asyncio.sleep(0)

        mock_play.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_cancelled_recursive_discovery_should_not_launch_player(
        self, video_player
    ):
        scan_started = threading.Event()
        scan_cancelled = threading.Event()

        def wait_until_cancelled(_folder_path, cancel_event):
            scan_started.set()
            cancel_event.wait(timeout=2)
            scan_cancelled.set()
            return ["/library/movie.mkv"]

        video_player.video_finder.find_videos_in_folder_recursive = MagicMock(
            side_effect=wait_until_cancelled
        )

        with patch.object(
            video_player.video_launcher,
            "play_videos_via_external_app",
            new_callable=AsyncMock,
        ) as mock_play:
            assert video_player.enqueue_playlist_from_folders(["/library"])
            await asyncio.wait_for(asyncio.to_thread(scan_started.wait), timeout=1)
            video_player.shutdown()
            await asyncio.wait_for(asyncio.to_thread(scan_cancelled.wait), timeout=1)
            await asyncio.sleep(0)

        mock_play.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_shutdown_during_launch_should_suppress_late_signals(
        self, video_player, tmp_path
    ):
        video_file = tmp_path / "movie.mkv"
        video_file.touch()
        launch_entered = asyncio.Event()
        finish_launch = asyncio.Event()
        started = MagicMock()
        failed = MagicMock()
        video_player.video_launch_started.connect(started)
        video_player.video_launch_failed.connect(failed)

        async def hold_launch(_path):
            launch_entered.set()
            await finish_launch.wait()
            return LaunchOutcome(True)

        with patch.object(
            video_player.video_launcher,
            "play_via_external_app",
            side_effect=hold_launch,
        ):
            assert video_player.play_video(str(video_file))
            await asyncio.wait_for(launch_entered.wait(), timeout=2)
            video_player.shutdown()
            finish_launch.set()
            await asyncio.wait_for(
                asyncio.gather(
                    *tuple(video_player._launch_tasks),
                    return_exceptions=True,
                ),
                timeout=2,
            )

        started.assert_not_called()
        failed.assert_not_called()

    @pytest.mark.asyncio
    async def test_shutdown_should_cancel_tracked_launch_task(
        self, video_player, tmp_path
    ):
        video_file = tmp_path / "movie.mkv"
        video_file.touch()
        launch_entered = asyncio.Event()
        launch_cancelled = asyncio.Event()

        async def hold_launch(_paths):
            launch_entered.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                launch_cancelled.set()
                raise

        with patch.object(
            video_player.video_launcher,
            "play_via_external_app",
            side_effect=hold_launch,
        ):
            assert video_player.play_video(str(video_file))
            await asyncio.wait_for(launch_entered.wait(), timeout=2)
            launch_tasks = tuple(video_player._launch_tasks)
            video_player.shutdown()

            await asyncio.wait_for(launch_cancelled.wait(), timeout=2)
            await asyncio.gather(*launch_tasks, return_exceptions=True)

        assert all(task.cancelled() for task in launch_tasks)
