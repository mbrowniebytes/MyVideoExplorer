from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel

DirectoryListingStatus = Literal[
    "ok", "missing", "not_directory", "unreadable", "partial"
]


@dataclass(slots=True)
class FileUtilDirectoryListing:
    items: list[FileUtilModel]
    status: DirectoryListingStatus
    error: OSError | None = None
    skipped_entry_count: int = 0
