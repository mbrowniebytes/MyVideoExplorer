from __future__ import annotations

import os
import re
import stat
import sys
import threading
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread

from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_scan_handle import FileScanHandle
from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util_async_scan_manager import (
    FileUtilAsyncScanManager,
)
from MyVideoExplorer.utils.filesystem.file_util_directory_listing import (
    FileUtilDirectoryListing,
)
from MyVideoExplorer.utils.filesystem.file_util_logger_protocol import (
    FileUtilLoggerProtocol,
)
from MyVideoExplorer.utils.filesystem.file_util_media_root_validator import (
    FileUtilMediaRootValidator,
)
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.file_util_path_finder import (
    FileUtilPathFinder,
)
from MyVideoExplorer.utils.filesystem.file_util_scan_cancelled_error import (
    FileUtilScanCancelledError,
)
from MyVideoExplorer.utils.filesystem.file_util_type import FileUtilType
from MyVideoExplorer.utils.filesystem.file_utils import FileUtils
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_result import (
    MediaRootValidationResult,
)

# Pattern for the non-empty, host-safe shape of media folder paths.
# It allows Unicode characters while rejecting C0/C1 controls and DEL.
# Runtime validation also rejects Unicode surrogate/control categories.
VALID_PATH_PATTERN = re.compile(r"^[^\x00-\x1F\x7F]+$")


def validate_path(path: str) -> tuple[bool, str]:
    """Validate a media folder path for OS-safe characters.

    Unlike name validation, paths are allowed to contain slashes and backslashes.
    This function rejects empty paths and filesystem control characters while
    allowing international and non-ASCII path names.

    Args:
        path: The path string to validate.

    Returns:
        A tuple of (is_valid, error_message). If valid, error_message is empty.
    """
    if not path:
        return False, "Path cannot be empty."
    if not VALID_PATH_PATTERN.fullmatch(path):
        return (
            False,
            "Path contains invalid characters or control characters.",
        )
    for character in path:
        if unicodedata.category(character) in {"Cc", "Cs"}:
            return (
                False,
                "Path contains invalid characters or control characters.",
            )
    return True, ""


class FileUtil:
    """Utility class for filesystem traversal, classification, and metadata extraction."""

    def __init__(
        self,
        log_util: FileUtilLoggerProtocol,
        path_utils: FileUtils | None = None,
        *,
        scan_delay_seconds: float = 0.0,
    ) -> None:
        if scan_delay_seconds < 0:
            raise ValueError("scan_delay_seconds cannot be negative")
        self.log_util = log_util
        self.path_utils = path_utils or FileUtils()
        self.file_type = FileUtilType()
        self.scan_delay_seconds = scan_delay_seconds
        self._async_scan_manager = FileUtilAsyncScanManager(self)
        self._media_root_validator = FileUtilMediaRootValidator(
            self, self._async_scan_manager
        )
        self._path_finder = FileUtilPathFinder(self)

        self.log_util.debug(f"__init__ {self.__class__.__name__}")

    @property
    def active_tasks(self) -> list[dict[str, Any]]:
        return self._async_scan_manager.active_tasks

    @property
    def _closed(self) -> bool:
        return self._async_scan_manager.closed

    @staticmethod
    def normalize_path(path: str | os.PathLike[str]) -> str:
        """Return a normalized filesystem path using forward-slash separators."""
        return FileUtils.resolve_path(Path(path).expanduser())

    @staticmethod
    def get_resource_path(relative_path: str) -> str:
        """Get absolute path to resource, works for dev and for PyInstaller."""
        meipass = getattr(sys, "_MEIPASS", None)
        base_path = (
            Path(meipass)
            if isinstance(meipass, str)
            else Path(__file__).resolve().parents[4]
        )
        return FileUtils.normalize_path(base_path / relative_path)

    def _raise_if_cancelled(
        self, cancellation_probe: Callable[[], bool] | None
    ) -> None:
        if cancellation_probe is not None and cancellation_probe():
            raise FileUtilScanCancelledError("Image scan cancelled")

    def _scan_directory(
        self,
        path: Path,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> list[os.DirEntry[str]]:
        """Scan a directory without serializing unrelated filesystem operations."""
        try:
            self._raise_if_cancelled(cancellation_probe)
            with os.scandir(path) as entries:
                scanned_entries = []
                for entry in entries:
                    self._raise_if_cancelled(cancellation_probe)
                    scanned_entries.append(entry)
                return sorted(scanned_entries, key=lambda entry: entry.name)
        except OSError as e:
            if self.log_util:
                normalized_path = self.path_utils.normalize_path(path)
                self.log_util.error(f"Failed to scan directory {normalized_path}: {e}")
            raise

    def list_directory_result(
        self,
        path: str,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> FileUtilDirectoryListing:
        """Return direct children and preserve directory-listing failures."""
        self._raise_if_cancelled(cancellation_probe)
        target = Path(path)
        try:
            target_stat = target.stat()
        except FileNotFoundError as error:
            if self.log_util:
                normalized_path = self.path_utils.normalize_path(target)
                self.log_util.error(
                    f"Directory does not exist {normalized_path}: {error}"
                )
            return FileUtilDirectoryListing([], "missing", error)
        except NotADirectoryError as error:
            if self.log_util:
                normalized_path = self.path_utils.normalize_path(target)
                self.log_util.error(
                    f"Path is not a directory {normalized_path}: {error}"
                )
            return FileUtilDirectoryListing([], "not_directory", error)
        except OSError as error:
            if self.log_util:
                normalized_path = self.path_utils.normalize_path(target)
                self.log_util.error(
                    f"Failed to inspect directory {normalized_path}: {error}"
                )
            return FileUtilDirectoryListing([], "unreadable", error)

        if not stat.S_ISDIR(target_stat.st_mode):
            return FileUtilDirectoryListing([], "not_directory")

        items: list[FileUtilModel] = []
        try:
            entries = self._scan_directory(target, cancellation_probe)
        except OSError as error:
            return FileUtilDirectoryListing([], "unreadable", error)

        first_entry_error = None
        skipped_entry_count = 0
        for entry in entries:
            self._raise_if_cancelled(cancellation_probe)
            try:
                if entry.is_dir(follow_symlinks=False):
                    items.append(self.build_folder_item(entry.path, depth=0))
                elif entry.is_file(follow_symlinks=False):
                    items.append(self.build_file_item(entry.path, depth=0))
            except OSError as error:
                if first_entry_error is None:
                    first_entry_error = error
                skipped_entry_count += 1
                if self.log_util:
                    normalized_path = self.path_utils.normalize_path(entry.path)
                    self.log_util.error(
                        f"Failed to inspect directory entry {normalized_path}: {error}"
                    )
                continue

        status = "partial" if skipped_entry_count else "ok"
        return FileUtilDirectoryListing(
            items, status, first_entry_error, skipped_entry_count
        )

    def list_directory(self, path: str) -> list[FileUtilModel]:
        """Return direct children for a folder, sorted by name."""
        return self.list_directory_result(path).items

    def get_child_dirs_result(
        self,
        path: str,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> FileUtilDirectoryListing:
        """Return directory children with the listing status preserved."""
        result = self.list_directory_result(path, cancellation_probe)
        return FileUtilDirectoryListing(
            [item for item in result.items if item.is_dir],
            result.status,
            result.error,
            result.skipped_entry_count,
        )

    def get_child_dirs(self, path: str) -> list[FileUtilModel]:
        """Return only directory children of a path."""
        return self.get_child_dirs_result(path).items

    def get_child_files_result(
        self,
        path: str,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> FileUtilDirectoryListing:
        """Return file children with the listing status preserved."""
        result = self.list_directory_result(path, cancellation_probe)
        return FileUtilDirectoryListing(
            [item for item in result.items if item.is_file],
            result.status,
            result.error,
            result.skipped_entry_count,
        )

    def get_child_files(self, path: str) -> list[FileUtilModel]:
        """Return only file children of a path."""
        return self.get_child_files_result(path).items

    def _get_files_from_path(
        self,
        path: str,
        depth: int = 0,
        callback: Callable[[list[FileUtilModel]], None] | None = None,
        *,
        issues: list[FileScanIssue] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[FileUtilModel]:
        return self._async_scan_manager.get_files_from_path(
            path,
            depth,
            callback,
            issues=issues,
            cancel_event=cancel_event,
        )

    def get_files_from_path_async(
        self,
        path: str,
        depth: int = 0,
        on_complete: Callable[[list[FileUtilModel]], None] | None = None,
        *,
        on_error: Callable[[FileScanFailure], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
    ) -> FileScanHandle:
        """Asynchronously collect directory and file metadata for a path."""
        return self._async_scan_manager.get_files_from_path_async(
            path,
            depth,
            on_complete,
            on_error=on_error,
            on_cancelled=on_cancelled,
        )

    def validate_media_roots_async(
        self,
        paths: Sequence[str],
        on_complete: Callable[[MediaRootValidationResult], None] | None = None,
        *,
        on_error: Callable[[Exception], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
    ) -> MediaRootValidationHandle:
        """Asynchronously classify configured roots and report probe issues."""
        return self._media_root_validator.validate_media_roots_async(
            paths,
            on_complete,
            on_error=on_error,
            on_cancelled=on_cancelled,
        )

    def _spawn_async_task(
        self,
        thread: QThread,
        worker: Any,
        dispatcher: Any,
        handle: FileScanHandle | MediaRootValidationHandle,
    ) -> None:
        self._async_scan_manager.spawn_async_task(thread, worker, dispatcher, handle)

    def _is_media_root(self, path: str) -> bool:
        return self._media_root_validator.is_media_root(path)

    def _validate_media_roots(
        self, paths: Sequence[str], handle: MediaRootValidationHandle
    ) -> MediaRootValidationResult:
        return self._media_root_validator.validate_media_roots(paths, handle)

    def _forget_task(self, thread: QThread) -> None:
        self._async_scan_manager.forget_task(thread)

    def close(self) -> tuple[Any, ...]:
        """Cancel and join filesystem tasks before dependencies are released."""
        return tuple(self._async_scan_manager.close())

    def get_images_from_folder(
        self,
        folder_path: str,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> tuple[list[str], str | None]:
        """Return all image paths and the first poster image path if found."""
        return self._path_finder.get_images_from_folder(folder_path, cancellation_probe)

    def build_folder_item(self, path: str, depth: int = 0) -> FileUtilModel:
        """Construct a FileUtilModel representing a directory."""
        target = Path(path)
        name = target.name
        full_path = self.path_utils.normalize_path(target)
        return FileUtilModel(
            type="dir",
            name=name,
            full_path=full_path,
            depth=depth,
        )

    def build_hierarchy_from_paths(
        self, paths: list[str], root_path: str
    ) -> list[FileUtilModel]:
        """Builds a hierarchy of FileUtilModel from a list of paths."""
        items: list[FileUtilModel] = []
        dir_paths = set()

        # 1. Collect all parent directories
        root = Path(self.path_utils.normalize_path(root_path))
        for path in paths:
            current = Path(path).parent
            while self.path_utils.is_same_or_descendant(current, root):
                if self.path_utils.normalize_path(current) not in dir_paths:
                    dir_paths.add(self.path_utils.normalize_path(current))
                if current == root:
                    break
                parent = current.parent
                if parent == current:
                    break
                current = parent

        # 2. Build items for dirs
        # Sort directories to ensure deterministic order similar to filesystem scans
        sorted_dirs = sorted(dir_paths, key=lambda p: p.lower())
        for p in sorted_dirs:
            if p == self.path_utils.normalize_path(root):
                continue

            # depth: number of levels below root_path
            relative = Path(p).relative_to(root)
            depth = len(relative.parts) if relative != Path() else 0

            items.append(self.build_folder_item(p, depth=depth))

        # 3. Build items for files
        # Sort files by parent directory then filename for consistent ordering
        sorted_paths = sorted(
            paths,
            key=lambda p: (
                self.path_utils.parent(p).lower(),
                self.path_utils.name(p).lower(),
            ),
        )
        for path in sorted_paths:
            # depth: number of levels below root_path + 1 for file
            relative = Path(path).relative_to(root)
            depth = len(relative.parts)
            items.append(self.build_file_item(path, depth=depth))

        return items

    def build_file_item(self, path: str, depth: int = 0) -> FileUtilModel:
        """Construct a FileUtilModel representing a file."""
        target = Path(path)
        return FileUtilModel(
            type="file",
            name=target.name,
            full_path=self.path_utils.normalize_path(target),
            depth=depth,
            file_type=self.classify_file(target.name),
        )

    def classify_file(self, name: str) -> str | None:
        return self.file_type.classify(name)

    def is_nfo_file(self, path: str) -> bool:
        return self.file_type.is_nfo_file(path)

    def is_video_file(self, path: str) -> bool:
        return self.file_type.is_video_file(path)

    def is_image_file(self, path: str) -> bool:
        return self.file_type.is_image_file(path)

    def find_first_file_by_extensions(self, path: str, exts: set[str]) -> str | None:
        """Find the first file in a directory matching any of the given extensions."""
        return self._path_finder.find_first_file_by_extensions(path, exts)

    def find_nfo_file(self, path: str) -> str | None:
        """Locate an NFO file, prioritizing standard media naming conventions."""
        return self._path_finder.find_nfo_file(path)

    def find_nfo_in_list(self, path: str, files: Sequence[str]) -> str | None:
        """Locate an NFO file in a given list of files, prioritizing standard media naming conventions."""
        return self._path_finder.find_nfo_in_list(path, files)

    @staticmethod
    def extract_year_from_path(path: str | os.PathLike[str]) -> int | None:
        """Extract a 4-digit release year from a file or folder path.

        Checks filename stem first, then parent folder name.
        Validates against years from 1900 through current_year + 10.
        """
        return FileUtilPathFinder.extract_year_from_path(path)
