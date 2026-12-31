from __future__ import annotations

from MyVideoExplorer.utils.filesystem.file_scan_issue import FileScanIssue
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel


class FileScanFailure(Exception):
    def __init__(self, partial_items: list[FileUtilModel], issues: list[FileScanIssue]):
        self.partial_items = partial_items
        self.issues = issues
        summary = "; ".join(f"{issue.path}: {issue.message}" for issue in issues)
        super().__init__(summary or "File scan failed")
