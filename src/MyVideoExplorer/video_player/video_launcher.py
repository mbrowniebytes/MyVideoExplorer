from __future__ import annotations

import asyncio
import logging
import ntpath
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.video_player import launch_outcome

# Debug aid: capture player stdout/stderr and the exit code, and wait for the
# player to exit before returning. Disabled by default because waiting blocks the
# launch coroutine until the user closes the player. Override without a code edit
# by setting MYVIDEOEXPLORER_CAPTURE_PLAYER_OUTPUT=1 in the environment.
CAPTURE_PLAYER_OUTPUT = os.environ.get(
    "MYVIDEOEXPLORER_CAPTURE_PLAYER_OUTPUT", ""
).lower() in ("1", "true", "yes")
IS_WINDOWS = os.name == "nt"
# GUI apps on Windows get a console attached to console-based players unless
# CREATE_NO_WINDOW suppresses it; GUI players are unaffected by this flag.
WINDOWS_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PLAYLIST_RETENTION_SECONDS = 30 * 24 * 60 * 60
WINDOWS_COMMAND_LIMIT = 30_000
POSIX_COMMAND_LIMIT = 128 * 1024


def parse_player_arguments(arguments: str | Sequence[str]) -> list[str]:
    """Convert legacy command-line text or structured arguments to argv."""
    if isinstance(arguments, str):
        parsed = (
            _split_windows_arguments(arguments)
            if IS_WINDOWS
            else shlex.split(arguments)
        )
    elif isinstance(arguments, Sequence):
        parsed = list(arguments)
        if any(not isinstance(argument, str) for argument in parsed):
            raise TypeError("Player arguments must be strings")
    else:
        raise TypeError("Player arguments must be text or a sequence of strings")

    if any("\0" in argument for argument in parsed):
        raise ValueError("Player arguments cannot contain NUL characters")
    return parsed


def _split_windows_arguments(arguments: str) -> list[str]:
    """Parse Windows command-line text without treating path backslashes as escapes."""
    result: list[str] = []
    index = 0
    length = len(arguments)
    while index < length:
        while index < length and arguments[index].isspace():
            index += 1
        if index == length:
            break

        value: list[str] = []
        quoted = False
        while index < length:
            if arguments[index].isspace() and not quoted:
                break
            if arguments[index] == "\\":
                start = index
                while index < length and arguments[index] == "\\":
                    index += 1
                slash_count = index - start
                if index < length and arguments[index] == '"':
                    value.extend("\\" * (slash_count // 2))
                    if slash_count % 2:
                        value.append('"')
                        index += 1
                    elif quoted and index + 1 < length and arguments[index + 1] == '"':
                        value.append('"')
                        index += 2
                    else:
                        quoted = not quoted
                        index += 1
                else:
                    value.extend("\\" * slash_count)
                continue
            if arguments[index] == '"':
                if quoted and index + 1 < length and arguments[index + 1] == '"':
                    value.append('"')
                    index += 2
                else:
                    quoted = not quoted
                    index += 1
                continue
            value.append(arguments[index])
            index += 1

        if quoted:
            raise ValueError("Unclosed quote in player arguments")
        result.append("".join(value))
        while index < length and arguments[index].isspace():
            index += 1
    return result


class VideoLauncher:
    """Handles the execution of video playback via system processes."""

    def __init__(self, log_util: LogUtil) -> None:
        self.log_util = log_util

    async def play_via_external_app(
        self, video_path: str
    ) -> launch_outcome.LaunchOutcome:
        """Opens the video using the operating system's default application."""
        normalized_path = FileUtils.normalize_path(video_path)
        if IS_WINDOWS:
            command = ["rundll32.exe", "url.dll,FileProtocolHandler", normalized_path]
        elif sys.platform == "darwin":
            command = ["open", normalized_path]
        else:
            command = ["xdg-open", normalized_path]
        return await self._launch_process(command)

    async def play_videos_via_external_app(
        self, video_paths: list[str]
    ) -> launch_outcome.LaunchOutcome:
        """Open an ordered playlist with the operating system's default application.

        For a single video, passes the file directly to avoid playlist format
        compatibility issues with OS default handlers. Multiple videos use a
        unique M3U playlist retained for a bounded period for delayed consumers.
        """
        if not video_paths:
            return launch_outcome.LaunchOutcome(False, "No videos were supplied")
        if len(video_paths) == 1:
            return await self.play_via_external_app(video_paths[0])

        playlist_path: Path | None = None
        try:
            playlist_path = self._write_playlist(video_paths, "os-default")
            self.log_util.info(
                f"Created playlist with {len(video_paths)} videos: {playlist_path}"
            )
            outcome = await self.play_via_external_app(str(playlist_path))
            if not outcome.successful:
                self._remove_playlist(playlist_path)
            return outcome
        except (OSError, ValueError) as error:
            self.log_util.error(f"Failed to create or open video playlist: {error}")
            if playlist_path is not None:
                self._remove_playlist(playlist_path)
            return launch_outcome.LaunchOutcome(False, str(error))

    async def play_via_player(
        self,
        executable: str,
        video_path: str,
        arguments: str | Sequence[str] = "",
    ) -> launch_outcome.LaunchOutcome:
        """Launch a configured player directly with the selected video file."""
        return await self.play_videos_via_player(executable, [video_path], arguments)

    async def play_videos_via_player(
        self,
        executable: str,
        video_paths: list[str],
        arguments: str | Sequence[str] = "",
    ) -> launch_outcome.LaunchOutcome:
        """Launch a configured player with an ordered list of media files."""
        try:
            if not executable.strip():
                return launch_outcome.LaunchOutcome(
                    False, "No player executable is configured"
                )
            if not video_paths:
                return launch_outcome.LaunchOutcome(False, "No videos were supplied")
            player_arguments = parse_player_arguments(arguments)
            use_native_vlc_paths = IS_WINDOWS and self._is_vlc(executable)
            launch_video_paths = [
                ntpath.normpath(FileUtils.normalize_path(video_path))
                if use_native_vlc_paths
                else FileUtils.normalize_path(video_path)
                for video_path in video_paths
            ]
            command = [executable, *player_arguments, *launch_video_paths]
            if self._command_is_too_long(command):
                if self._is_vlc(executable):
                    return await self._enqueue_via_playlist(
                        executable, video_paths, player_arguments
                    )
                return launch_outcome.LaunchOutcome(
                    False,
                    "The player command exceeds the safe argument limit and "
                    "this player has no configured playlist capability",
                )
            return await self._launch_process(
                command,
                clean_environment=True,
                capture_output=CAPTURE_PLAYER_OUTPUT,
            )
        except Exception as e:  # noqa: BLE001 - launch must not crash caller, returns outcome
            self.log_util.error(
                f"Failed to launch configured player '{executable}': {e}"
            )
            return launch_outcome.LaunchOutcome(False, str(e))

    async def enqueue_via_player(
        self,
        executable: str,
        video_paths: list[str],
        arguments: str | Sequence[str] = "",
    ) -> launch_outcome.LaunchOutcome:
        """Enqueue videos to a configured player.

        Creates a unique M3U playlist in the app's tmp/ folder to avoid CLI
        argument length limits and ensure consistent behavior across players.
        """
        if not video_paths:
            return launch_outcome.LaunchOutcome(False, "No videos were supplied")
        return await self._enqueue_via_playlist(executable, video_paths, arguments)

    @staticmethod
    def _playlist_player_name(executable: str) -> str:
        name = Path(executable).stem
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-_")
        return safe_name or "player"

    @staticmethod
    def _write_playlist(video_paths: list[str], player_name: str) -> Path:
        tmp_dir = Path("tmp")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        VideoLauncher._prune_old_playlists(tmp_dir)
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix=f"myvideoexplorer-{player_name}-",
                suffix=".m3u8",
                dir=tmp_dir,
                delete=False,
            ) as playlist:
                temp_path = Path(playlist.name)
                playlist.write("#EXTM3U\n")
                playlist.writelines(
                    f"{Path(video_path).resolve().as_uri()}\n"
                    for video_path in video_paths
                )
                playlist.flush()
            return temp_path.resolve()
        except Exception:
            if temp_path is not None:
                VideoLauncher._remove_playlist(temp_path)
            raise

    @staticmethod
    def _prune_old_playlists(tmp_dir: Path) -> None:
        cutoff = time.time() - PLAYLIST_RETENTION_SECONDS
        try:
            for playlist_path in tmp_dir.glob("myvideoexplorer-*.m3u8"):
                try:
                    if playlist_path.stat().st_mtime < cutoff:
                        playlist_path.unlink()
                except OSError as error:
                    # A player may still hold or be opening an older playlist.
                    VideoLauncher._log_playlist_cleanup_error(playlist_path, error)
        except OSError as error:
            VideoLauncher._log_playlist_cleanup_error(tmp_dir, error)

    @staticmethod
    def _remove_playlist(playlist_path: Path) -> None:
        try:
            playlist_path.unlink(missing_ok=True)
        except OSError as error:
            VideoLauncher._log_playlist_cleanup_error(playlist_path, error)

    @staticmethod
    def _log_playlist_cleanup_error(path: Path, error: OSError) -> None:
        logging.getLogger(__name__).warning(
            "Could not clean stale player playlist %s: %s", path, error
        )

    @staticmethod
    def _is_vlc(executable: str) -> bool:
        """Check if the executable is VLC by checking its basename."""
        basename = Path(FileUtils.normalize_path(executable)).name.casefold()
        return basename in {"vlc", "vlc.exe"}

    @staticmethod
    def _command_is_too_long(command: list[str]) -> bool:
        if IS_WINDOWS:
            return len(subprocess.list2cmdline(command)) >= WINDOWS_COMMAND_LIMIT
        command_size = sum(len(os.fsencode(argument)) + 1 for argument in command)
        return command_size >= POSIX_COMMAND_LIMIT

    async def _enqueue_via_playlist(
        self,
        executable: str,
        video_paths: list[str],
        arguments: str | Sequence[str] = "",
    ) -> launch_outcome.LaunchOutcome:
        """Launch a player with a unique, retained M3U playlist."""
        playlist_path: Path | None = None
        try:
            if not executable.strip():
                return launch_outcome.LaunchOutcome(
                    False, "No player executable is configured"
                )
            player_name = self._playlist_player_name(executable)
            playlist_path = self._write_playlist(video_paths, player_name)
            self.log_util.info(
                f"Created player playlist with {len(video_paths)} videos: {playlist_path}"
            )

            player_arguments = parse_player_arguments(arguments)
            normalized_playlist = (
                os.path.normpath(str(playlist_path))
                if IS_WINDOWS
                else str(playlist_path)
            )
            command = [executable, *player_arguments, normalized_playlist]
            outcome = await self._launch_process(
                command,
                clean_environment=True,
                capture_output=CAPTURE_PLAYER_OUTPUT,
            )
            if not outcome.started:
                self._remove_playlist(playlist_path)
            return outcome
        except Exception as e:  # noqa: BLE001 - launch must not crash caller, returns outcome
            self.log_util.error(f"Failed to launch player with playlist: {e}")
            if playlist_path is not None:
                self._remove_playlist(playlist_path)
            return launch_outcome.LaunchOutcome(False, str(e))

    @staticmethod
    def _clean_environment() -> dict[str, str]:
        return {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith(("QT_", "QML_"))
        }

    async def _launch_process(
        self,
        command: list[str],
        cwd: str | None = None,
        *,
        clean_environment: bool = True,
        capture_output: bool = False,
    ) -> launch_outcome.LaunchOutcome:
        """Report successful process creation, not whether playback actually began."""
        started = False
        return_code: int | None = None
        try:
            command_line = (
                subprocess.list2cmdline(command) if IS_WINDOWS else shlex.join(command)
            )
            self.log_util.info(f"Executing video command: {command_line}")
            process_env = self._clean_environment() if clean_environment else None
            if IS_WINDOWS:
                output, return_code = await asyncio.to_thread(
                    self._launch_windows_process,
                    command,
                    process_env,
                    cwd,
                    capture_output,
                )
                started = True
            else:
                if capture_output:
                    process = await asyncio.create_subprocess_exec(
                        *command,
                        env=process_env,
                        cwd=cwd,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                    )
                    started = True
                    output, _ = await process.communicate()
                    return_code = process.returncode
                else:
                    await asyncio.create_subprocess_exec(
                        *command, env=process_env, cwd=cwd
                    )
                    started = True

            if capture_output:
                if output:
                    output_text = (
                        output.decode(errors="replace")
                        if isinstance(output, bytes)
                        else output
                    )
                    self.log_util.info(f"Video player output: {output_text.strip()}")
                self.log_util.info(
                    f"Video player process exited with return code {return_code}"
                )
            error = (
                f"Player process exited with return code {return_code}"
                if return_code not in (None, 0)
                else None
            )
            if error is not None:
                self.log_util.error(error)
            return launch_outcome.LaunchOutcome(started, error, return_code)
        except Exception as e:  # noqa: BLE001 - subprocess spawning raises varied errors
            self.log_util.error(f"Failed to launch process '{command[0]}': {e}")
            return launch_outcome.LaunchOutcome(started, str(e), return_code)

    @staticmethod
    def _launch_windows_process(
        command: list[str],
        process_env: dict[str, str] | None,
        cwd: str | None,
        capture_output: bool,
    ) -> tuple[bytes | None, int | None]:
        if capture_output:
            process = subprocess.Popen(
                command,
                env=process_env,
                cwd=cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            output, _ = process.communicate()
            return output, process.returncode

        subprocess.Popen(
            command,
            env=process_env,
            cwd=cwd,
            creationflags=WINDOWS_CREATE_NO_WINDOW,
        )
        return None, None
