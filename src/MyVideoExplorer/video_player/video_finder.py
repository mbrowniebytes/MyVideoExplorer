from __future__ import annotations

import os
import re
import stat
import threading
from pathlib import Path

from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.video_player import recursive_discovery_result


class VideoFinder:
    """Utility class to locate video files within the file system."""

    VIDEO_EXT_PRIORITY = (".mkv", ".mp4", ".avi", ".ts", ".mpg", ".mpeg", ".m4v")
    VIDEO_EXTS = frozenset(VIDEO_EXT_PRIORITY)
    IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"})

    def __init__(self, log_util: LogUtil) -> None:
        self.log_util = log_util

    def find_videos_in_folder(
        self,
        folder_path: str | None,
        cancel_event: threading.Event | None = None,
    ) -> list[str]:
        """Return videos directly inside a folder in natural filename order."""
        folder = Path(folder_path) if folder_path else None
        if folder is None:
            return []

        try:
            videos = []
            for item in folder.iterdir():
                if cancel_event is not None and cancel_event.is_set():
                    return []
                if (
                    stat.S_ISREG(item.stat().st_mode)
                    and item.suffix.lower() in self.VIDEO_EXTS
                ):
                    videos.append(item)
        except OSError as error:
            self.log_util.error(f"Error listing videos in {folder_path}: {error}")
            raise

        videos.sort(key=self._video_sort_key)
        return [FileUtils.normalize_path(video) for video in videos]

    def find_videos_in_folder_recursive(
        self,
        folder_path: str | None,
        cancel_event: threading.Event | None = None,
    ) -> recursive_discovery_result.RecursiveDiscoveryResult:
        """Discover videos recursively and report whether traversal completed."""
        folder = Path(folder_path) if folder_path else None
        if folder is None:
            return recursive_discovery_result.RecursiveDiscoveryResult(
                status="error", error="Folder does not exist"
            )

        videos: list[Path] = []
        first_error: OSError | None = None
        directories = [folder]
        while directories:
            if cancel_event is not None and cancel_event.is_set():
                return recursive_discovery_result.RecursiveDiscoveryResult(
                    status="cancelled"
                )
            current_directory = directories.pop()
            try:
                with os.scandir(current_directory) as entries:
                    for entry in entries:
                        if cancel_event is not None and cancel_event.is_set():
                            return recursive_discovery_result.RecursiveDiscoveryResult(
                                status="cancelled"
                            )
                        try:
                            entry_stat = entry.stat(follow_symlinks=False)
                            if stat.S_ISDIR(entry_stat.st_mode):
                                directories.append(Path(entry.path))
                                continue
                            if stat.S_ISLNK(entry_stat.st_mode):
                                entry_stat = entry.stat(follow_symlinks=True)
                                if stat.S_ISDIR(entry_stat.st_mode):
                                    continue
                            if (
                                stat.S_ISREG(entry_stat.st_mode)
                                and Path(entry.name).suffix.lower() in self.VIDEO_EXTS
                            ):
                                videos.append(Path(entry.path))
                        except OSError as error:
                            if first_error is None:
                                first_error = error
            except OSError as error:
                if first_error is None:
                    first_error = error

        ordered_videos = self._normalize_discovered_videos(videos)
        if first_error is not None:
            self.log_util.error(
                f"Error listing videos recursively in {folder}: {first_error}"
            )
            return recursive_discovery_result.RecursiveDiscoveryResult(
                status="partial" if ordered_videos else "error",
                videos=ordered_videos,
                error=str(first_error),
            )

        return recursive_discovery_result.RecursiveDiscoveryResult(
            status="complete", videos=ordered_videos
        )

    def _normalize_discovered_videos(self, videos: list[Path]) -> tuple[str, ...]:
        videos.sort(key=self._video_sort_key)
        return tuple(FileUtils.normalize_path(video) for video in videos)

    @classmethod
    def _video_sort_key(
        cls, item: Path
    ) -> tuple[list[tuple[int, int | str]], str, str]:
        path = str(item)
        return cls._natural_sort_key(path), path.casefold(), path

    @staticmethod
    def _natural_sort_key(filename: str) -> list[tuple[int, int | str]]:
        return [
            (0, int(part)) if part.isdigit() else (1, part.casefold())
            for part in re.split(r"(\d+)", filename)
        ]

    def find_associated_video(
        self,
        folder_path: str | None,
        cancel_event: threading.Event | None = None,
    ) -> str | None:
        """
        Searches for a video file.

        Priority logic:
        1. If a video file is provided, returns it directly.
        2. If an image/nfo path is provided, looks in the file's directory for a video with the same stem or first video.
        3. If a folder path is provided, returns the first video found in the directory.
        """

        folder_path_obj = Path(folder_path) if folder_path else None
        if folder_path_obj is None:
            return None

        suffix = folder_path_obj.suffix.lower()
        if suffix in self.VIDEO_EXTS:
            return (
                FileUtils.normalize_path(folder_path_obj)
                if folder_path_obj.is_file()
                else None
            )

        if suffix in self.IMAGE_EXTS or suffix == ".nfo":
            parent = folder_path_obj.parent
            matching_video = self._find_same_stem_video(
                parent, folder_path_obj.stem, cancel_event
            )
            if matching_video is not None:
                return FileUtils.normalize_path(matching_video)
            folder_path_obj = parent

        if not stat.S_ISDIR(folder_path_obj.stat().st_mode):
            self.log_util.warning(f"{folder_path} not a dir")
            return None

        videos = self.find_videos_in_folder(str(folder_path_obj), cancel_event)
        return videos[0] if videos else None

    def _find_same_stem_video(
        self,
        folder: Path,
        stem: str,
        cancel_event: threading.Event | None = None,
    ) -> Path | None:
        try:
            candidates = []
            for item in folder.iterdir():
                if cancel_event is not None and cancel_event.is_set():
                    return None
                if (
                    item.is_file()
                    and item.stem.casefold() == stem.casefold()
                    and item.suffix.casefold() in self.VIDEO_EXTS
                ):
                    candidates.append(item)
        except OSError as error:
            self.log_util.error(f"Error listing matching videos in {folder}: {error}")
            return None

        extension_priority = {
            extension: index for index, extension in enumerate(self.VIDEO_EXT_PRIORITY)
        }
        candidates.sort(
            key=lambda item: (
                extension_priority[item.suffix.casefold()],
                item.name.casefold(),
                item.name,
            )
        )
        return candidates[0] if candidates else None
