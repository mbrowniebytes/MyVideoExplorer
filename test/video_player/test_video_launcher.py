from __future__ import annotations

import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from MyVideoExplorer.video_player.launch_outcome import LaunchOutcome
from MyVideoExplorer.video_player.video_launcher import (
    VideoLauncher,
    parse_player_arguments,
)


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
async def test_windows_launches_file_through_system_association():
    launcher = VideoLauncher(MagicMock())

    with patch.object(
        launcher,
        "_launch_process",
        new_callable=AsyncMock,
    ) as mock_launch:
        with patch.dict(
            "MyVideoExplorer.video_player.video_launcher.os.environ",
            {"QT_PLUGIN_PATH": "app/qt/plugins", "KEEP_ME": "value"},
        ):
            await launcher.play_via_external_app(r"C:\Videos\My Movie.mp4")

    args, _kwargs = mock_launch.call_args
    command = args[0]
    assert command == [
        "rundll32.exe",
        "url.dll,FileProtocolHandler",
        "C:/Videos/My Movie.mp4",
    ]


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
@patch("MyVideoExplorer.video_player.video_launcher.os.path.normpath")
async def test_windows_launches_configured_player_with_video_path(
    mock_normpath,
):
    log_util = MagicMock()
    launcher = VideoLauncher(log_util)
    mock_normpath.side_effect = lambda p: p

    with (
        patch(
            "MyVideoExplorer.video_player.video_launcher.CAPTURE_PLAYER_OUTPUT",
            True,
        ),
        patch.object(
            launcher,
            "_launch_process",
            new_callable=AsyncMock,
        ) as mock_launch,
        patch.dict(
            "MyVideoExplorer.video_player.video_launcher.os.environ",
            {"QT_PLUGIN_PATH": "app/qt/plugins", "KEEP_ME": "value"},
        ),
    ):
        await launcher.play_via_player(
            r"C:\Apps\VLC\vlc.exe", r"C:\Videos\My Movie.mp4"
        )

    args, _kwargs = mock_launch.call_args
    command = args[0]
    assert command == ["C:\\Apps\\VLC\\vlc.exe", "C:/Videos/My Movie.mp4"]
    assert _kwargs.get("clean_environment") is True
    assert _kwargs.get("capture_output") is True


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
async def test_vlc_output_capture_is_disabled_by_default():
    log_util = MagicMock()
    launcher = VideoLauncher(log_util)

    with patch.object(
        launcher, "_launch_process", new_callable=AsyncMock
    ) as mock_launch:
        await launcher.play_via_player(
            r"C:\Apps\VLC\vlc.exe", r"C:\Videos\My Movie.mp4"
        )

    _args, _kwargs = mock_launch.call_args
    assert _kwargs.get("capture_output") is False
    assert _kwargs.get("clean_environment") is True


@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
def test_windows_argument_text_should_preserve_path_backslashes():
    assert parse_player_arguments(
        r'--config "C:\Profiles\Media Player\player.ini" --cache C:\media\cache'
    ) == [
        "--config",
        r"C:\Profiles\Media Player\player.ini",
        "--cache",
        r"C:\media\cache",
    ]


@pytest.mark.parametrize(
    ("argument_text", "expected"),
    [
        (
            '--profile="C:\\Users\\Me\\player.ini"',
            ["--profile=C:\\Users\\Me\\player.ini"],
        ),
        ('--title "The ""quoted"" video"', ["--title", 'The "quoted" video']),
        ('--flag ""', ["--flag", ""]),
    ],
)
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
def test_windows_argument_parser_should_handle_embedded_quotes_and_empty_values(
    argument_text, expected
):
    assert parse_player_arguments(argument_text) == expected


@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
def test_windows_argument_parser_should_reject_unclosed_quotes():
    with pytest.raises(ValueError, match="Unclosed quote"):
        parse_player_arguments('--profile "incomplete')


@pytest.mark.parametrize(
    ("executable", "supports_playlist_fallback"),
    [
        (r"C:\Program Files\VideoLAN\VLC\vlc.exe", True),
        ("/usr/bin/vlc", True),
        ("C:/players/notvlc-player.exe", False),
        ("C:/players/vlc-wrapper.exe", False),
    ],
)
def test_vlc_detection_should_match_only_supported_executable_names(
    executable, supports_playlist_fallback
):
    assert VideoLauncher._is_vlc(executable) is supports_playlist_fallback


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
@patch("MyVideoExplorer.video_player.video_launcher.os.path.normpath")
async def test_windows_arguments_should_preserve_unquoted_backslashes(mock_normpath):
    launcher = VideoLauncher(MagicMock())
    mock_normpath.side_effect = lambda path: path

    with patch.object(
        launcher, "_launch_process", new_callable=AsyncMock
    ) as mock_launch:
        await launcher.play_via_player(
            r"C:\Apps\custom.exe",
            r"C:\Videos\Movie.mkv",
            r'--config "C:\Profiles\Media Player\player.ini"',
        )

    launch_call = mock_launch.await_args
    assert launch_call is not None
    command = launch_call.args[0]
    assert command[1:] == [
        "--config",
        r"C:\Profiles\Media Player\player.ini",
        "C:/Videos/Movie.mkv",
    ]


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
@patch("MyVideoExplorer.video_player.video_launcher.os.path.normpath")
async def test_custom_player_uses_windows_path_and_clean_environment(
    mock_normpath,
):
    launcher = VideoLauncher(MagicMock())
    mock_normpath.side_effect = lambda p: p

    with patch.object(
        launcher, "_launch_process", new_callable=AsyncMock
    ) as mock_launch:
        await launcher.play_via_player(
            r"C:\Apps\Custom\player.exe", r"C:\Videos\My Movie.mp4"
        )

    args, _kwargs = mock_launch.call_args
    command = args[0]
    assert command == ["C:\\Apps\\Custom\\player.exe", "C:/Videos/My Movie.mp4"]
    assert _kwargs.get("clean_environment") is True
    assert _kwargs.get("capture_output") is False


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
@patch("MyVideoExplorer.video_player.video_launcher.os.path.normpath")
async def test_custom_arguments_are_passed_before_video_path(mock_normpath):
    log_util = MagicMock()
    launcher = VideoLauncher(log_util)
    mock_normpath.side_effect = lambda p: p

    with patch.object(
        launcher, "_launch_process", new_callable=AsyncMock
    ) as mock_launch:
        await launcher.play_via_player(
            r"C:\Apps\Custom\player.exe",
            r"C:\Videos\My Movie.mp4",
            '--fullscreen --profile "My Profile"',
        )

    args, _kwargs = mock_launch.call_args
    command = args[0]
    assert command == [
        "C:\\Apps\\Custom\\player.exe",
        "--fullscreen",
        "--profile",
        "My Profile",
        "C:/Videos/My Movie.mp4",
    ]
    assert _kwargs.get("clean_environment") is True
    assert _kwargs.get("capture_output") is False


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
@patch("MyVideoExplorer.video_player.video_launcher.os.path.normpath")
async def test_configured_player_receives_all_playlist_paths(mock_normpath):
    launcher = VideoLauncher(MagicMock())
    mock_normpath.side_effect = lambda p: p

    with patch.object(
        launcher, "_launch_process", new_callable=AsyncMock
    ) as mock_launch:
        await launcher.play_videos_via_player(
            r"C:\Apps\VLC\vlc.exe",
            [r"C:\Videos\Episode 1.mkv", r"C:\Videos\Episode 2.mkv"],
            "--fullscreen",
        )

    args, _ = mock_launch.call_args
    command = args[0]
    assert command == [
        "C:\\Apps\\VLC\\vlc.exe",
        "--fullscreen",
        "C:/Videos/Episode 1.mkv",
        "C:/Videos/Episode 2.mkv",
    ]


@pytest.mark.asyncio
async def test_external_app_opens_all_videos_from_a_playlist(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    launcher = VideoLauncher(MagicMock())
    video_paths = ["/media/Episode 1.mkv", "/media/Episode 2.mkv"]

    with patch.object(
        launcher, "play_via_external_app", new_callable=AsyncMock
    ) as mock_open:
        await launcher.play_videos_via_external_app(video_paths)

    await_args = mock_open.await_args
    assert await_args is not None
    playlist_path = Path(await_args.args[0])
    assert playlist_path.is_absolute(), (
        "Playlist path should be absolute for OS default handler"
    )
    assert playlist_path.parent == tmp_path / "tmp"
    assert playlist_path.name.startswith("myvideoexplorer-os-default-")
    assert playlist_path.suffix == ".m3u8"
    assert playlist_path.read_text(encoding="utf-8").splitlines() == [
        "#EXTM3U",
        Path(video_paths[0]).resolve().as_uri(),
        Path(video_paths[1]).resolve().as_uri(),
    ]


@pytest.mark.asyncio
async def test_concurrent_external_playlist_requests_should_use_distinct_files(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    launchers = [VideoLauncher(MagicMock()), VideoLauncher(MagicMock())]
    playlist_paths = []

    async def hold_playlist(path):
        playlist_paths.append(Path(path))
        return LaunchOutcome(True)

    for launcher in launchers:
        launcher.play_via_external_app = AsyncMock(side_effect=hold_playlist)

    await asyncio.gather(
        *(
            launcher.play_videos_via_external_app(
                [f"/media/episode-{index}.mkv", f"/media/episode-{index + 1}.mkv"]
            )
            for index, launcher in enumerate(launchers)
        )
    )

    assert len(set(playlist_paths)) == 2
    assert all(path.exists() for path in playlist_paths)
    actual_contents = {
        tuple(path.read_text(encoding="utf-8").splitlines()) for path in playlist_paths
    }
    expected_contents = {
        (
            "#EXTM3U",
            Path(f"/media/episode-{index}.mkv").resolve().as_uri(),
            Path(f"/media/episode-{index + 1}.mkv").resolve().as_uri(),
        )
        for index in range(2)
    }
    assert actual_contents == expected_contents


@pytest.mark.asyncio
async def test_single_video_via_external_app_passes_file_directly():
    """When there's only one video, pass it directly without creating a playlist."""
    launcher = VideoLauncher(MagicMock())
    video_path = "/media/Movie.mkv"

    with patch.object(
        launcher, "play_via_external_app", new_callable=AsyncMock
    ) as mock_open:
        await launcher.play_videos_via_external_app([video_path])

    await_args = mock_open.await_args
    assert await_args is not None
    assert await_args.args[0] == video_path


@pytest.mark.asyncio
async def test_enqueue_uses_temp_playlist_even_for_one_video(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    launcher = VideoLauncher(MagicMock())
    video_path = "/media/Movie.mkv"

    with patch.object(
        launcher, "_launch_process", new_callable=AsyncMock
    ) as mock_launch:
        await launcher.enqueue_via_player("/players/vlc", [video_path])

    await_args = mock_launch.await_args
    assert await_args is not None
    command = await_args.args[0]
    playlist_path = Path(command[-1])
    assert command[0] == "/players/vlc"
    assert playlist_path.is_absolute()
    assert playlist_path.parent == tmp_path / "tmp"
    assert playlist_path.name.startswith("myvideoexplorer-vlc-")
    assert playlist_path.suffix == ".m3u8"
    assert playlist_path.read_text(encoding="utf-8").splitlines() == [
        "#EXTM3U",
        Path(video_path).resolve().as_uri(),
    ]


@pytest.mark.asyncio
async def test_failed_player_launch_should_remove_its_playlist(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    launcher = VideoLauncher(MagicMock())

    with patch.object(
        launcher,
        "_launch_process",
        new_callable=AsyncMock,
        return_value=LaunchOutcome(False, "executable not found"),
    ) as mock_launch:
        outcome = await launcher.enqueue_via_player("/players/custom", ["/movie.mkv"])

    launch_call = mock_launch.await_args
    assert launch_call is not None
    playlist_path = Path(launch_call.args[0][-1])
    assert not outcome.started
    assert not playlist_path.exists()


@pytest.mark.asyncio
async def test_stale_playlists_should_be_pruned_by_age(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    playlist_dir = tmp_path / "tmp"
    playlist_dir.mkdir()
    stale_playlist = playlist_dir / "myvideoexplorer-vlc-stale.m3u8"
    stale_playlist.write_text("#EXTM3U\n", encoding="utf-8")
    os.utime(stale_playlist, (0, 0))

    new_playlist = VideoLauncher._write_playlist(["/media/movie.mkv"], "vlc")

    assert new_playlist.exists()
    assert not stale_playlist.exists()


@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
def test_windows_launch_without_capture_sets_create_no_window():
    from MyVideoExplorer.video_player import video_launcher as vl

    with patch("MyVideoExplorer.video_player.video_launcher.subprocess.Popen") as popen:
        output, return_code = VideoLauncher._launch_windows_process(
            ["player.exe"], None, None, False
        )

    _args, kwargs = popen.call_args
    assert kwargs["creationflags"] == vl.WINDOWS_CREATE_NO_WINDOW
    assert kwargs["creationflags"] == getattr(
        __import__("subprocess"), "CREATE_NO_WINDOW", 0
    )
    assert output is None
    assert return_code is None


@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
def test_windows_capture_launch_pipes_output():
    process = MagicMock()
    process.communicate.return_value = (b"output", None)
    process.returncode = 0
    with patch(
        "MyVideoExplorer.video_player.video_launcher.subprocess.Popen",
        return_value=process,
    ) as popen:
        output, return_code = VideoLauncher._launch_windows_process(
            ["player.exe"], None, None, True
        )

    _args, kwargs = popen.call_args
    assert kwargs["stdout"] == __import__("subprocess").PIPE
    assert kwargs["stderr"] == __import__("subprocess").STDOUT
    assert output == b"output"
    assert return_code == 0


@pytest.mark.parametrize(
    ("env_value", "expected"),
    [
        ("1", True),
        ("true", True),
        ("YES", True),
        ("", False),
        ("0", False),
        (None, False),
    ],
)
def test_capture_player_output_switch_reads_environment(
    monkeypatch, env_value, expected
):
    import importlib

    from MyVideoExplorer.video_player import video_launcher as vl

    if env_value is None:
        monkeypatch.delenv("MYVIDEOEXPLORER_CAPTURE_PLAYER_OUTPUT", raising=False)
    else:
        monkeypatch.setenv("MYVIDEOEXPLORER_CAPTURE_PLAYER_OUTPUT", env_value)

    importlib.reload(vl)
    assert vl.CAPTURE_PLAYER_OUTPUT is expected


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.IS_WINDOWS", True)
async def test_malformed_player_arguments_should_fail_before_process_creation():
    launcher = VideoLauncher(MagicMock())
    with patch.object(
        launcher, "_launch_process", new_callable=AsyncMock
    ) as mock_launch:
        outcome = await launcher.play_via_player(
            "player.exe", "C:/media/movie.mkv", '--profile "incomplete'
        )

    assert not outcome.started
    assert "Unclosed quote" in (outcome.error or "")
    mock_launch.assert_not_awaited()


@pytest.mark.asyncio
@patch("MyVideoExplorer.video_player.video_launcher.CAPTURE_PLAYER_OUTPUT", True)
async def test_process_creation_with_nonzero_exit_should_report_started_and_failure():
    launcher = VideoLauncher(MagicMock())
    if os.name == "nt":
        launch_patch = patch.object(
            launcher, "_launch_windows_process", return_value=(b"player error", 7)
        )
    else:
        process = MagicMock()
        process.communicate = AsyncMock(return_value=(b"player error", None))
        process.returncode = 7
        launch_patch = patch(
            "MyVideoExplorer.video_player.video_launcher.asyncio.create_subprocess_exec",
            new_callable=AsyncMock,
            return_value=process,
        )
    with launch_patch:
        outcome = await launcher._launch_process(["player.exe"])

    assert outcome.started
    assert outcome.return_code == 7
    assert not outcome.successful


@pytest.mark.asyncio
async def test_player_creation_failure_should_report_not_started():
    launcher = VideoLauncher(MagicMock())
    if os.name == "nt":
        launch_patch = patch.object(
            launcher,
            "_launch_windows_process",
            side_effect=OSError("executable not found"),
        )
    else:
        launch_patch = patch(
            "MyVideoExplorer.video_player.video_launcher.asyncio.create_subprocess_exec",
            new_callable=AsyncMock,
            side_effect=OSError("executable not found"),
        )
    with launch_patch:
        outcome = await launcher._launch_process(["missing.exe"])

    assert not outcome.started
    assert "executable not found" in (outcome.error or "")


@pytest.mark.asyncio
async def test_long_vlc_command_should_fall_back_to_unique_playlist(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    launcher = VideoLauncher(MagicMock())
    with (
        patch.object(launcher, "_command_is_too_long", return_value=True),
        patch.object(
            launcher,
            "_launch_process",
            new_callable=AsyncMock,
            return_value=LaunchOutcome(True),
        ) as mock_launch,
    ):
        outcome = await launcher.play_videos_via_player(
            r"C:\Apps\VLC\vlc.exe",
            [f"/media/episode-{index}.mkv" for index in range(500)],
        )

    launch_call = mock_launch.await_args
    assert launch_call is not None
    command = launch_call.args[0]
    assert outcome.successful
    assert len(command) == 2
    assert Path(command[-1]).suffix == ".m3u8"


@pytest.mark.asyncio
async def test_long_command_for_player_without_playlist_support_should_fail():
    launcher = VideoLauncher(MagicMock())
    with patch.object(launcher, "_command_is_too_long", return_value=True):
        outcome = await launcher.play_videos_via_player(
            "custom-player", [f"/media/episode-{index}.mkv" for index in range(500)]
        )

    assert not outcome.started
    assert "no configured playlist capability" in (outcome.error or "")
