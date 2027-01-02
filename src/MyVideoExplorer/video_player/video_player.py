from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QMainWindow

from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.video_player.launch_outcome import LaunchOutcome
from MyVideoExplorer.video_player.recursive_discovery_result import (
    RecursiveDiscoveryResult,
)
from MyVideoExplorer.video_player.video_finder import (
    VideoFinder,
)
from MyVideoExplorer.video_player.video_launcher import VideoLauncher


class VideoPlayer(QObject):
    """
    Controller for video playback UI and orchestration.

    Playback methods return whether a launch request was scheduled. The
    ``video_launch_started`` and ``video_launch_failed`` signals report its outcome.
    """

    video_launch_requested = Signal(str)
    video_launch_started = Signal(str)
    video_launch_failed = Signal(str, str)

    def __init__(self, file_util: FileUtil, log_util: LogUtil) -> None:
        super().__init__()
        self.log_util = log_util
        self.file_util = file_util
        self.video_finder = VideoFinder(log_util)
        self.video_launcher = VideoLauncher(log_util)
        self.active_folder_path: str | None = None
        self.main_window: QMainWindow | None = None
        self.internal_playback_engine: Any | None = None
        self._pending_discovery: set[threading.Event] = set()
        self._launch_tasks: set[asyncio.Task[None]] = set()
        self._closing = False
        self.destroyed.connect(self._on_destroyed)
        self.log_util.debug(f"Initializing {self.__class__.__name__}")

    def _schedule_request(
        self,
        request_path: str,
        discover: Callable[
            [threading.Event],
            str | list[str] | RecursiveDiscoveryResult | None,
        ],
        launch: Callable[[list[str]], Awaitable[LaunchOutcome]],
    ) -> bool:
        """Queue filesystem discovery off the GUI thread and report the launch result."""
        if self._closing:
            return False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.log_util.warning("Cannot start video discovery without an event loop")
            return False

        cancel_event = threading.Event()
        self._pending_discovery.add(cancel_event)
        self.video_launch_requested.emit(request_path)

        async def run_request() -> None:
            try:
                discovery_result = await asyncio.to_thread(discover, cancel_event)
                if cancel_event.is_set() or self._closing:
                    return
                if isinstance(discovery_result, RecursiveDiscoveryResult):
                    if discovery_result.status == "cancelled":
                        return
                    if discovery_result.status in {"partial", "error"}:
                        message = (
                            f"Recursive video discovery was {discovery_result.status}"
                            f" for {request_path}"
                        )
                        if discovery_result.error:
                            message = f"{message}: {discovery_result.error}"
                        self.log_util.error(message)
                        self.video_launch_failed.emit(request_path, message)
                        return
                    discovery_result = list(discovery_result.videos)
                video_paths = (
                    [discovery_result]
                    if isinstance(discovery_result, str) and discovery_result
                    else list(discovery_result or [])
                )
                if not video_paths:
                    message = f"No video file found for {request_path}"
                    self.log_util.warning(message)
                    self.video_launch_failed.emit(request_path, message)
                    return

                outcome = await launch(video_paths)
                if self._closing:
                    return
                if outcome.started:
                    self.video_launch_started.emit(video_paths[0])
                if not outcome.successful:
                    message = outcome.error or "Player process was not started"
                    self.log_util.error(
                        f"Video launch failed for {request_path}: {message}"
                    )
                    self.video_launch_failed.emit(request_path, message)
            except Exception as error:  # noqa: BLE001 - async task must not crash loop
                message = str(error)
                self.log_util.error(
                    f"Video launch request failed for {request_path}: {message}"
                )
                if not self._closing:
                    self.video_launch_failed.emit(request_path, message)
            finally:
                self._pending_discovery.discard(cancel_event)

        task = loop.create_task(run_request())
        self._launch_tasks.add(task)
        task.add_done_callback(self._launch_tasks.discard)
        return True

    def cancel_pending_discovery(self) -> None:
        """Cooperatively stop file searches that have not reached the player yet."""
        for cancel_event in tuple(self._pending_discovery):
            cancel_event.set()

    def shutdown(self) -> None:
        """Prevent new requests, stop discovery, and drain launch tasks."""
        self._closing = True
        self.cancel_pending_discovery()
        tasks = tuple(task for task in self._launch_tasks if not task.done())
        for task in tasks:
            task.cancel()
        if tasks:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                return
            loop.call_soon_threadsafe(
                lambda remaining=tasks: asyncio.gather(
                    *remaining,
                    return_exceptions=True,
                )
            )

    def _on_destroyed(self, *_args: Any) -> None:
        self.shutdown()

    def build(self) -> QMainWindow:
        """Constructs the main video player window."""
        self.main_window = QMainWindow()
        self.main_window.setWindowTitle("Video Player")
        self.main_window.resize(1200, 800)
        return self.main_window

    def set_folder_path(self, folder_path: str) -> None:
        """Sets the directory context for video discovery."""
        self.active_folder_path = folder_path

    def play_video(self, folder_path: str | None = None) -> bool:
        """
        Locates and plays a video.
        If source_image_path is provided, it tries to find a matching video name.
        """

        search_path = folder_path or self.active_folder_path
        if not search_path:
            self.log_util.warning("No video file found to play.")
            return False
        return self._schedule_request(
            search_path,
            lambda cancel_event: self.video_finder.find_associated_video(
                search_path, cancel_event
            ),
            lambda paths: self.video_launcher.play_via_external_app(paths[0]),
        )

    def play_folder_with_external_app(self, folder_path: str | None) -> bool:
        """Open all videos in a folder as one OS-default playlist."""
        if not folder_path:
            self.log_util.warning(f"No video files found in folder: {folder_path}")
            return False
        return self._schedule_request(
            folder_path,
            lambda cancel_event: self.video_finder.find_videos_in_folder(
                folder_path, cancel_event
            ),
            self.video_launcher.play_videos_via_external_app,
        )

    def play_video_with_player(
        self,
        executable: str,
        source_path: str,
        arguments: str | Sequence[str] = "",
    ) -> bool:
        """Find the selected media's video and launch it with a configured player."""
        if not source_path:
            self.log_util.warning("No video file found to play.")
            return False
        return self._schedule_request(
            source_path,
            lambda cancel_event: self.video_finder.find_associated_video(
                source_path, cancel_event
            ),
            lambda paths: self.video_launcher.play_via_player(
                executable, paths[0], arguments
            ),
        )

    def play_folder_with_player(
        self,
        executable: str,
        folder_path: str,
        arguments: str | Sequence[str] = "",
    ) -> bool:
        """Launch every video directly in a folder with a configured player."""
        if not folder_path:
            self.log_util.warning(f"No video files found in folder: {folder_path}")
            return False
        return self._schedule_request(
            folder_path,
            lambda cancel_event: self.video_finder.find_videos_in_folder(
                folder_path, cancel_event
            ),
            lambda paths: self.video_launcher.play_videos_via_player(
                executable, paths, arguments
            ),
        )

    def enqueue_folder_playlist(
        self,
        folder_path: str | None,
        executable: str | None = None,
        arguments: str | list[str] = "",
    ) -> bool:
        """Enqueue all videos in a folder to a player.

        Configured players receive a unique M3U8 playlist; the OS-default
        handler receives a playlist when multiple videos are selected.
        Falls back to OS default player if no executable is provided.
        """
        if not folder_path:
            self.log_util.warning(f"No video files found in folder: {folder_path}")
            return False

        async def launch(video_paths: list[str]) -> LaunchOutcome:
            if executable:
                return await self.video_launcher.enqueue_via_player(
                    executable, video_paths, arguments
                )
            return await self.video_launcher.play_videos_via_external_app(video_paths)

        return self._schedule_request(
            folder_path,
            lambda cancel_event: self.video_finder.find_videos_in_folder(
                folder_path, cancel_event
            ),
            launch,
        )

    def enqueue_playlist_from_folders(
        self,
        folder_paths: list[str],
        executable: str | None = None,
        arguments: str | Sequence[str] = "",
    ) -> bool:
        """Enqueue all videos from the given folder list.

        Collects videos from each folder and its subfolders. Videos are
        deduplicated so overlapping folder hierarchies do not produce duplicates.
        """
        if not folder_paths:
            return False
        self.log_util.info(f"Enqueue playlist from {len(folder_paths)} folders")

        def discover(cancel_event: threading.Event) -> RecursiveDiscoveryResult:
            seen: set[str] = set()
            video_paths: list[str] = []
            partial_error: str | None = None
            for folder_path in folder_paths:
                if cancel_event.is_set():
                    return RecursiveDiscoveryResult(status="cancelled")
                result = self.video_finder.find_videos_in_folder_recursive(
                    folder_path, cancel_event
                )
                if isinstance(result, list):
                    result = RecursiveDiscoveryResult(
                        status="complete",
                        videos=tuple(result),
                    )
                if result.status == "cancelled":
                    return result
                if result.status in {"partial", "error"}:
                    partial_error = (
                        result.error or f"Discovery failed for {folder_path}"
                    )
                if result.videos:
                    for video_path in result.videos:
                        identity = FileUtils.path_identity(video_path)
                        if identity not in seen:
                            seen.add(identity)
                            video_paths.append(video_path)
                    self.log_util.debug(
                        f"Found {len(result.videos)} videos in {folder_path}"
                    )
            self.log_util.info(f"Collected {len(video_paths)} total videos")
            if partial_error:
                return RecursiveDiscoveryResult(
                    status="partial" if video_paths else "error",
                    videos=tuple(video_paths),
                    error=partial_error,
                )
            return RecursiveDiscoveryResult(
                status="complete",
                videos=tuple(video_paths),
            )

        async def launch(video_paths: list[str]) -> LaunchOutcome:
            if executable:
                return await self.video_launcher.enqueue_via_player(
                    executable, video_paths, arguments
                )
            return await self.video_launcher.play_videos_via_external_app(video_paths)

        return self._schedule_request(", ".join(folder_paths), discover, launch)

    def enqueue_video_paths(
        self,
        video_paths: list[str],
        executable: str | None = None,
        arguments: str | Sequence[str] = "",
    ) -> bool:
        """Enqueue the supplied video paths without discovering files on disk."""
        deduplicated_paths: list[str] = []
        seen: set[str] = set()
        for path in video_paths:
            identity = FileUtils.path_identity(path)
            if identity not in seen:
                seen.add(identity)
                deduplicated_paths.append(path)
        if not deduplicated_paths:
            self.log_util.warning("No filtered video files to enqueue.")
            return False

        async def launch(paths: list[str]) -> LaunchOutcome:
            if executable:
                return await self.video_launcher.enqueue_via_player(
                    executable, paths, arguments
                )
            return await self.video_launcher.play_videos_via_external_app(paths)

        return self._schedule_request(
            deduplicated_paths[0], lambda _cancel_event: deduplicated_paths, launch
        )

    def stop_video(self) -> None:
        """Stops the current internal playback session."""
        if self.internal_playback_engine:
            self.internal_playback_engine.stop()

    def apply_theme(self) -> None:
        """Applies consistent styling to the player window."""
        if self.main_window is None:
            return

        theme_font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self.main_window.setFont(theme_font)
        self.main_window.setStyleSheet(APP_THEME.app_qss())
