from __future__ import annotations


class FileUtilScanCancelledError(RuntimeError):
    """Raised when a directory scan is interrupted by its cancellation probe."""
