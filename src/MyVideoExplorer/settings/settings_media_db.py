from __future__ import annotations

from pathlib import Path

from MyVideoExplorer.utils.filesystem.file_util import FileUtils


def same_media_database_path(first: Path, second: Path) -> bool:
    """Compare database paths using the host platform's path identity rules."""
    return FileUtils.path_identity(first) == FileUtils.path_identity(second)


def rename_media_database_file(old_db: Path, new_db: Path) -> bool:
    """Rename one media database without replacing an existing destination."""
    if same_media_database_path(old_db, new_db):
        return False
    if new_db.exists():
        raise ValueError(
            f"The database file '{new_db.name}' already exists. "
            "Please choose a unique media name."
        )
    if not old_db.exists():
        return False

    try:
        old_db.replace(new_db)
    except OSError as error:
        raise OSError(
            f"Unable to rename database file from '{old_db.name}' to '{new_db.name}'. "
            f"Original media name kept. Details: {error}"
        ) from error
    return True
