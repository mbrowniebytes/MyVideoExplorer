from __future__ import annotations

import datetime as dt
import ntpath
import os
import posixpath
import re
import stat
import sys
import threading
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath
from time import sleep
from typing import Any, Protocol

from PySide6.QtCore import Qt, QThread

from MyVideoExplorer.utils.filesystem.file_util_directory_listing import (
    FileUtilDirectoryListing,
)
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.file_util_type import FileUtilType
from MyVideoExplorer.utils.filesystem.file_util_worker import (
    FileScanFailure,
    FileScanHandle,
    FileScanIssue,
    FileUtilMediaRootValidationDispatcher,
    FileUtilMediaRootValidationWorker,
    FileUtilScanDispatcher,
    FileUtilWorker,
    MediaRootValidationHandle,
    MediaRootValidationIssue,
    MediaRootValidationResult,
)


class _FileUtilLogger(Protocol):
    def debug(
        self, message: str, *, extra_info: dict[str, Any] | None = None
    ) -> None: ...

    def error(
        self, message: str, *, extra_info: dict[str, Any] | None = None
    ) -> None: ...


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


class FileUtils:
    """Shared POSIX path normalization and comparison helpers."""

    @staticmethod
    def normalize_path(path: str | os.PathLike[str]) -> str:
        """Normalize path separators and dot segments without trimming names."""
        value = os.fspath(path).replace("\\", "/")
        if not value:
            return ""
        if FileUtils._is_windows_path(value):
            return ntpath.normpath(value).replace("\\", "/")
        return posixpath.normpath(value)

    @staticmethod
    def _is_windows_path(path: str) -> bool:
        return (len(path) >= 2 and path[1] == ":") or path.startswith("//")

    @staticmethod
    def resolve_path(path: str | os.PathLike[str]) -> str:
        """Resolve a path and return it with POSIX separators."""
        return (
            Path(FileUtils.normalize_path(path))
            .expanduser()
            .resolve(strict=False)
            .as_posix()
        )

    @staticmethod
    def parent(path: str | os.PathLike[str]) -> str:
        return PurePosixPath(FileUtils.normalize_path(path)).parent.as_posix()

    @staticmethod
    def name(path: str | os.PathLike[str]) -> str:
        return PurePosixPath(FileUtils.normalize_path(path)).name

    @staticmethod
    def suffix(path: str | os.PathLike[str]) -> str:
        return PurePosixPath(FileUtils.normalize_path(path)).suffix

    @staticmethod
    def depth(path: str | os.PathLike[str]) -> int:
        return len(PurePosixPath(FileUtils.normalize_path(path)).parts)

    @staticmethod
    def join(path: str | os.PathLike[str], *parts: str) -> str:
        return PurePosixPath(FileUtils.normalize_path(path)).joinpath(*parts).as_posix()

    @staticmethod
    def is_same_or_descendant(
        path: str | os.PathLike[str], root: str | os.PathLike[str]
    ) -> bool:
        """Compare lexical path components without resolving filesystem symlinks."""
        path_parts = FileUtils.path_parts(path)
        root_parts = FileUtils.path_parts(root)
        return bool(
            path_parts
            and root_parts
            and len(path_parts) >= len(root_parts)
            and path_parts[: len(root_parts)] == root_parts
        )

    @staticmethod
    def path_identity(path: str | os.PathLike[str]) -> str:
        """Normalize path identity using host rules without resolving symlinks."""
        normalized = FileUtils.normalize_path(path)
        if not normalized or normalized == "/":
            return normalized
        return (
            normalized.lower()
            if os.name == "nt" or FileUtils._is_windows_path(normalized)
            else normalized
        )

    @staticmethod
    def path_parts(path: str | os.PathLike[str]) -> tuple[str, ...]:
        """Return normalized path components for boundary-safe comparisons."""
        identity = FileUtils.path_identity(path)
        if not identity:
            return ()
        if FileUtils._is_windows_path(identity):
            drive, tail = ntpath.splitdrive(identity)
            absolute = drive.startswith("//") or tail.startswith("/")
            components = PurePosixPath(tail).parts
            if components and components[0] == "/":
                components = components[1:]
            root = "/" if absolute else "."
            return (drive.lower(), root, *components)
        return PurePosixPath(identity).parts

    @staticmethod
    def is_dir_accessible(path: str | os.PathLike[str]) -> bool:
        directory = Path(path)
        return directory.is_dir() and os.access(directory, os.R_OK | os.X_OK)


class FileUtilScanCancelledError(RuntimeError):
    """Raised when a directory scan is interrupted by its cancellation probe."""


class FileUtil:
    """Utility class for filesystem traversal, classification, and metadata extraction."""

    def __init__(
        self,
        log_util: _FileUtilLogger,
        path_utils: FileUtils | None = None,
        *,
        scan_delay_seconds: float = 0.0,
    ) -> None:
        if scan_delay_seconds < 0:
            raise ValueError("scan_delay_seconds cannot be negative")
        self.log_util = log_util
        self.path_utils = path_utils or FileUtils()
        self.file_type = FileUtilType()
        self._scan_lock = threading.Lock()
        self.active_tasks: list[dict[str, Any]] = []
        self.scan_delay_seconds = scan_delay_seconds
        self._closed = False

        self.log_util.debug(f"__init__ {self.__class__.__name__}")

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

    def list_directory_result(self, path: str) -> FileUtilDirectoryListing:
        """Return direct children and preserve directory-listing failures."""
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
            entries = self._scan_directory(target)
        except OSError as error:
            return FileUtilDirectoryListing([], "unreadable", error)

        first_entry_error = None
        skipped_entry_count = 0
        for entry in entries:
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

    def get_child_dirs_result(self, path: str) -> FileUtilDirectoryListing:
        """Return directory children with the listing status preserved."""
        result = self.list_directory_result(path)
        return FileUtilDirectoryListing(
            [item for item in result.items if item.is_dir],
            result.status,
            result.error,
            result.skipped_entry_count,
        )

    def get_child_dirs(self, path: str) -> list[FileUtilModel]:
        """Return only directory children of a path."""
        return self.get_child_dirs_result(path).items

    def get_child_files_result(self, path: str) -> FileUtilDirectoryListing:
        """Return file children with the listing status preserved."""
        result = self.list_directory_result(path)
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
        """Asynchronously collect directory and file metadata for a path."""
        if issues is None:
            issues = []
        if cancel_event is not None and cancel_event.is_set():
            return []

        target = Path(path)
        try:
            entries = self._scan_directory(target)
        except Exception as error:  # noqa: BLE001 - scan must survive bad directory
            issues.append(FileScanIssue(str(target), str(error)))
            if callback:
                callback([])
            return []

        items: list[FileUtilModel] = []
        for entry in entries:
            if cancel_event is not None and cancel_event.is_set():
                break
            try:
                if self.scan_delay_seconds:
                    sleep(self.scan_delay_seconds)
                if entry.is_dir(follow_symlinks=False):
                    folder_item = self.build_folder_item(entry.path, depth=depth)
                    items.append(folder_item)
                    items.extend(
                        self._get_files_from_path(
                            entry.path,
                            depth + 1,
                            callback,
                            issues=issues,
                            cancel_event=cancel_event,
                        )
                    )
                elif entry.is_file(follow_symlinks=False):
                    items.append(self.build_file_item(entry.path, depth=depth))
            except OSError as error:
                issues.append(FileScanIssue(entry.path, str(error)))
                if self.log_util:
                    self.log_util.error(f"Failed to inspect {entry.path}: {error}")
            except Exception as error:  # noqa: BLE001 - scan must survive bad entry
                issues.append(FileScanIssue(entry.path, str(error)))
                if self.log_util:
                    self.log_util.error(f"Failed to inspect {entry.path}: {error}")

        if callback:
            callback(items)

        return items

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
        if self._closed:
            raise RuntimeError("FileUtil is closed")
        thread = QThread()
        handle = FileScanHandle()
        worker = FileUtilWorker(self, path, depth, handle)
        dispatcher = FileUtilScanDispatcher(
            self,
            thread,
            handle,
            on_complete,
            on_error,
            on_cancelled,
        )
        worker.moveToThread(thread)

        task = {
            "thread": thread,
            "worker": worker,
            "dispatcher": dispatcher,
            "handle": handle,
        }
        with self._scan_lock:
            self.active_tasks.append(task)

        thread.started.connect(worker.run)
        worker.completed.connect(
            dispatcher.set_completed, Qt.ConnectionType.DirectConnection
        )
        worker.failed.connect(dispatcher.set_failed, Qt.ConnectionType.DirectConnection)
        worker.cancelled.connect(
            dispatcher.set_cancelled, Qt.ConnectionType.DirectConnection
        )
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(dispatcher.dispatch)
        thread.finished.connect(thread.deleteLater)
        try:
            thread.start()
        except Exception:
            self._forget_task(thread)
            worker.deleteLater()
            dispatcher.deleteLater()
            thread.deleteLater()
            raise
        return handle

    def validate_media_roots_async(
        self,
        paths: Sequence[str],
        on_complete: Callable[[MediaRootValidationResult], None] | None = None,
        *,
        on_error: Callable[[Exception], None] | None = None,
        on_cancelled: Callable[[], None] | None = None,
    ) -> MediaRootValidationHandle:
        """Asynchronously classify configured roots and report probe issues."""
        if self._closed:
            raise RuntimeError("FileUtil is closed")
        normalized_paths = tuple(self.path_utils.normalize_path(path) for path in paths)
        thread = QThread()
        handle = MediaRootValidationHandle()
        worker = FileUtilMediaRootValidationWorker(self, normalized_paths, handle)
        dispatcher = FileUtilMediaRootValidationDispatcher(
            self,
            thread,
            handle,
            on_complete,
            on_error,
            on_cancelled,
        )
        worker.moveToThread(thread)

        task = {
            "thread": thread,
            "worker": worker,
            "dispatcher": dispatcher,
            "handle": handle,
        }
        with self._scan_lock:
            self.active_tasks.append(task)

        thread.started.connect(worker.run)
        worker.completed.connect(
            dispatcher.set_completed, Qt.ConnectionType.DirectConnection
        )
        worker.failed.connect(dispatcher.set_failed, Qt.ConnectionType.DirectConnection)
        worker.cancelled.connect(
            dispatcher.set_cancelled, Qt.ConnectionType.DirectConnection
        )
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(dispatcher.dispatch)
        thread.finished.connect(thread.deleteLater)
        try:
            thread.start()
        except Exception:
            self._forget_task(thread)
            worker.deleteLater()
            dispatcher.deleteLater()
            thread.deleteLater()
            raise
        return handle

    def _is_media_root(self, path: str) -> bool:
        return Path(path).is_dir()

    def _validate_media_roots(
        self, paths: Sequence[str], handle: MediaRootValidationHandle
    ) -> MediaRootValidationResult:
        valid_roots: list[str] = []
        invalid_roots: list[str] = []
        issues: list[MediaRootValidationIssue] = []

        for path in paths:
            if handle.is_cancelled:
                break
            if not path:
                invalid_roots.append(path)
                continue
            try:
                if self._is_media_root(path):
                    valid_roots.append(path)
                else:
                    invalid_roots.append(path)
            except OSError as error:
                invalid_roots.append(path)
                issues.append(MediaRootValidationIssue(path, str(error)))

        return MediaRootValidationResult(
            tuple(valid_roots), tuple(invalid_roots), tuple(issues)
        )

    def _forget_task(self, thread: QThread) -> None:
        with self._scan_lock:
            self.active_tasks = [
                task for task in self.active_tasks if task["thread"] is not thread
            ]

    def close(self) -> None:
        """Cancel and join filesystem tasks before dependencies are released."""
        if self._closed:
            return
        self._closed = True
        with self._scan_lock:
            tasks = list(self.active_tasks)
        for task in tasks:
            task["handle"].cancel()
        for task in tasks:
            thread = task["thread"]
            thread.wait()
            task["dispatcher"].dispatch()

    def get_images_from_folder(
        self,
        folder_path: str,
        cancellation_probe: Callable[[], bool] | None = None,
    ) -> tuple[list[str], str | None]:
        """Return all image paths and the first poster image path if found."""
        self._raise_if_cancelled(cancellation_probe)
        target = Path(folder_path)
        if not target.is_dir():
            # print(f"get_images_from_folder: target: {target}")
            return [], None

        posters = []
        fanarts = []
        others = []

        try:
            if cancellation_probe is None:
                entries = self._scan_directory(target)
            else:
                entries = self._scan_directory(target, cancellation_probe)
        except OSError:
            return [], None

        for entry in entries:
            self._raise_if_cancelled(cancellation_probe)
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                if self.is_image_file(entry.path):
                    stem = Path(entry.name).stem.casefold()
                    normalized_path = self.path_utils.normalize_path(entry.path)
                    if self.file_type.is_poster_file(entry.name):
                        posters.append(normalized_path)
                    elif stem.endswith("fanart"):
                        fanarts.append(normalized_path)
                    else:
                        others.append(normalized_path)
            except OSError:
                continue

        self._raise_if_cancelled(cancellation_probe)
        images = posters + fanarts + others
        posters.sort(key=lambda p: len(Path(p).stem))
        poster_path = posters[0] if posters else None

        return images, poster_path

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
        target = Path(path)
        if not target.is_dir():
            return None

        try:
            entries = self._scan_directory(target)
        except OSError:
            return None

        for entry in entries:
            try:
                if (
                    entry.is_file(follow_symlinks=False)
                    and Path(entry.name).suffix.casefold() in exts
                ):
                    return self.path_utils.normalize_path(entry.path)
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
                for entry in self._scan_directory(target)
                if entry.is_file(follow_symlinks=False)
            ]
        except OSError:
            return None
        return self.find_nfo_in_list(path, files)

    def find_nfo_in_list(self, path: str, files: Sequence[str]) -> str | None:
        """Locate an NFO file in a given list of files, prioritizing standard media naming conventions."""
        candidates = sorted(
            (file_name for file_name in files if self.file_type.is_nfo_file(file_name)),
            key=lambda file_name: (file_name.casefold(), file_name),
        )
        priorities = {"movie.nfo": 0, "tvshow.nfo": 1}
        candidates.sort(
            key=lambda file_name: (
                priorities.get(
                    PurePosixPath(file_name.replace("\\", "/")).name.casefold(), 2
                ),
                file_name.casefold(),
                file_name,
            )
        )
        if candidates:
            return self.path_utils.normalize_path(Path(path, candidates[0]))
        return None

    @staticmethod
    def extract_year_from_path(path: str | os.PathLike[str]) -> int | None:
        """Extract a 4-digit release year from a file or folder path.

        Checks filename stem first, then parent folder name.
        Validates against years from 1900 through current_year + 10.
        """
        if not path:
            return None

        path_obj = Path(path)
        candidates = [path_obj.stem, path_obj.parent.name]
        max_year = dt.datetime.now(dt.UTC).year + 10

        for text in candidates:
            if not text:
                continue

            # 1. Prefer parenthesized or bracketed 4-digit years: (1999), [2021]
            bracketed = re.findall(r"[\(\[\{]\s*(\d{4})\s*[\)\]\}]", text)
            for match in reversed(bracketed):
                year = int(match)
                if 1900 <= year <= max_year:
                    return year

            # 2. Match delimited 4-digit years: .1999., _2021_, -1999-, " 2021 "
            delimited = re.findall(r"(?<![A-Za-z0-9])(\d{4})(?![A-Za-z0-9])", text)
            for match in reversed(delimited):
                year = int(match)
                if 1900 <= year <= max_year:
                    return year

        return None
