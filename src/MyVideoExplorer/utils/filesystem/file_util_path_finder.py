from __future__ import annotations

import datetime as dt
import os
import re
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

from MyVideoExplorer.utils.filesystem.file_util_worker_host_protocol import (
    FileUtilWorkerHost,
)


class FileUtilPathFinder:
    """Locate media-related files and extract metadata encoded in paths."""

    def __init__(self, file_util: FileUtilWorkerHost) -> None:
        self.file_util = file_util

    def get_images_from_folder(
        self,
        folder_path: str,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> tuple[list[str], str | None]:
        """Return image paths, prioritizing poster images for the poster result."""
        self.file_util._raise_if_cancelled(cancellation_probe)
        target = Path(folder_path)
        if not target.is_dir():
            return [], None

        posters = []
        fanarts = []
        others = []
        try:
            if cancellation_probe is None:
                entries = self.file_util._scan_directory(target)
            else:
                entries = self.file_util._scan_directory(target, cancellation_probe)
        except OSError:
            return [], None

        for entry in entries:
            self.file_util._raise_if_cancelled(cancellation_probe)
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                if self.file_util.is_image_file(entry.path):
                    stem = Path(entry.name).stem.casefold()
                    normalized_path = self.file_util.path_utils.normalize_path(
                        entry.path
                    )
                    if self.file_util.file_type.is_poster_file(entry.name):
                        posters.append(normalized_path)
                    elif stem.endswith("fanart"):
                        fanarts.append(normalized_path)
                    else:
                        others.append(normalized_path)
            except OSError:
                continue

        self.file_util._raise_if_cancelled(cancellation_probe)
        images = posters + fanarts + others
        posters.sort(key=lambda path: len(Path(path).stem))
        poster_path = posters[0] if posters else None
        return images, poster_path

    def find_first_file_by_extensions(self, path: str, exts: set[str]) -> str | None:
        """Find the first file in a directory matching any of the given extensions."""
        target = Path(path)
        if not target.is_dir():
            return None
        try:
            entries = self.file_util._scan_directory(target)
        except OSError:
            return None

        for entry in entries:
            try:
                if (
                    entry.is_file(follow_symlinks=False)
                    and Path(entry.name).suffix.casefold() in exts
                ):
                    return self.file_util.path_utils.normalize_path(entry.path)
            except OSError:
                continue
        return None

    def find_nfo_file(self, path: str) -> str | None:
        """Locate an NFO file, prioritizing standard media naming conventions."""
        target = Path(path)
        if not target.is_dir():
            return None
        try:
            files = [
                entry.name
                for entry in self.file_util._scan_directory(target)
                if entry.is_file(follow_symlinks=False)
            ]
        except OSError:
            return None
        return self.find_nfo_in_list(path, files)

    def find_nfo_in_list(self, path: str, files: Sequence[str]) -> str | None:
        """Select a conventional NFO name deterministically from a file list."""
        candidates = sorted(
            (name for name in files if self.file_util.file_type.is_nfo_file(name)),
            key=lambda name: (name.casefold(), name),
        )
        priorities = {"movie.nfo": 0, "tvshow.nfo": 1}
        candidates.sort(
            key=lambda name: (
                priorities.get(
                    PurePosixPath(name.replace("\\", "/")).name.casefold(), 2
                ),
                name.casefold(),
                name,
            )
        )
        if candidates:
            return self.file_util.path_utils.normalize_path(Path(path, candidates[0]))
        return None

    @staticmethod
    def extract_year_from_path(path: str | os.PathLike[str]) -> int | None:
        """Extract a plausible release year from a filename or parent folder."""
        if not path:
            return None

        path_obj = Path(path)
        candidates = [path_obj.stem, path_obj.parent.name]
        max_year = dt.datetime.now(dt.UTC).year + 10
        for text in candidates:
            if not text:
                continue
            bracketed = re.findall(r"[(\[{]\s*(\d{4})\s*[)\]}]", text)
            for match in reversed(bracketed):
                year = int(match)
                if 1900 <= year <= max_year:
                    return year

            delimited = re.findall(r"(?<![A-Za-z0-9])(\d{4})(?![A-Za-z0-9])", text)
            for match in reversed(delimited):
                year = int(match)
                if 1900 <= year <= max_year:
                    return year
        return None
