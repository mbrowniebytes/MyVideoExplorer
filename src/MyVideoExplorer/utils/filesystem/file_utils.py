from __future__ import annotations

import ntpath
import os
import posixpath
from pathlib import Path, PurePosixPath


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
