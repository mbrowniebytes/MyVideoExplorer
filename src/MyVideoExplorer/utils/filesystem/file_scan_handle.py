from __future__ import annotations

from MyVideoExplorer.utils.filesystem.file_util_task_handle import FileUtilTaskHandle


class FileScanHandle(FileUtilTaskHandle):
    """Cooperative cancellation token for a background file scan."""
