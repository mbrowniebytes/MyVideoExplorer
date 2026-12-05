from __future__ import annotations

from pathlib import PurePosixPath

from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel


def merge_folder_rows(
    items: list[FileUtilModel],
    folders_by_path: dict[str, FileUtilModel],
    folders: list[FileUtilModel],
) -> None:
    """Deduplicate folders within one media root and prefer media-folder icons."""
    for folder in folders:
        normalized_path = FileUtils.path_identity(folder.full_path)
        existing = folders_by_path.get(normalized_path)
        if existing is None:
            folders_by_path[normalized_path] = folder
            items.append(folder)
        elif folder.icon_name is None:
            existing.icon_name = None


def build_folder_rows(file_path: str, media_root: str) -> list[FileUtilModel]:
    """Return a media file's parent folders, marking derived ancestors as open folders."""
    normalized_file_path = _normalize_path(file_path)
    normalized_root = _normalize_path(media_root)
    if not normalized_file_path or not normalized_root:
        return []

    if not FileUtils.is_same_or_descendant(normalized_file_path, normalized_root):
        return []
    file_identity_parts = FileUtils.path_parts(normalized_file_path)
    root_identity_parts = FileUtils.path_parts(normalized_root)
    if file_identity_parts == root_identity_parts:
        return []

    file_parts = PurePosixPath(normalized_file_path).parts
    root_parts = PurePosixPath(normalized_root).parts
    relative_parts = file_parts[len(root_parts) :]
    directory_parts = relative_parts[:-1]
    return [
        FileUtilModel(
            type="dir",
            name=part,
            full_path=PurePosixPath(*file_parts[: len(root_parts) + index]).as_posix(),
            depth=index - 1,
            icon_name="fa6s.folder-open" if index < len(directory_parts) else None,
        )
        for index, part in enumerate(directory_parts, start=1)
    ]


def _normalize_path(path: str) -> str:
    return FileUtils.normalize_path(path)
