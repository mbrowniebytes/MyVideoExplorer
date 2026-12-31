from __future__ import annotations

from MyVideoExplorer.utils.filesystem.file_util_task_handle import FileUtilTaskHandle


class MediaRootValidationHandle(FileUtilTaskHandle):
    """Cooperative cancellation token for background media-root validation."""
