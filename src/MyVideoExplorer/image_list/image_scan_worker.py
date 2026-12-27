from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from MyVideoExplorer.image_list.image_scan_result import ImageScanResult
from MyVideoExplorer.utils.filesystem.file_util import (
    FileUtil,
    FileUtilScanCancelledError,
)
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


class ImageScanWorker(QThread):
    """Discover image/poster paths for one folder without blocking the GUI thread."""

    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        file_util: FileUtil,
        folder_path: str,
        cancel_event: threading.Event,
        nfo_parse_util: NfoParseUtil,
        preferred_image_path: str | None = None,
    ) -> None:
        super().__init__()
        self.file_util = file_util
        self.folder_path = folder_path
        self.cancel_event = cancel_event
        self.nfo_parse_util = nfo_parse_util
        self.preferred_image_path = preferred_image_path

    def cancel(self) -> None:
        self.requestInterruption()
        self.cancel_event.set()

    def run(self) -> None:
        if self._is_cancelled():
            self.cancelled.emit()
            return
        try:
            images, poster_path = self.file_util.get_images_from_folder(
                self.folder_path, cancellation_probe=self._is_cancelled
            )
            if self._is_cancelled():
                self.cancelled.emit()
                return

            selected_image_path = self._select_image(images, poster_path)
            image_data = None
            nfo = None
            if selected_image_path is not None:
                decoded_image = QImage(selected_image_path)
                if not decoded_image.isNull():
                    image_data = decoded_image

                if self._is_cancelled():
                    self.cancelled.emit()
                    return
                nfo = self.nfo_parse_util.parse_nfo_folder(self.folder_path)
        except FileUtilScanCancelledError:
            self.cancelled.emit()
            return
        except Exception as error:  # noqa: BLE001 - worker boundary, emits to UI
            if self._is_cancelled():
                self.cancelled.emit()
            else:
                self.failed.emit(str(error))
            return
        if self._is_cancelled():
            self.cancelled.emit()
            return
        self.completed.emit(
            ImageScanResult(
                images=images,
                poster_path=poster_path,
                selected_image_path=selected_image_path,
                image_data=image_data,
                nfo=nfo,
            )
        )

    def _select_image(self, images: list[str], poster_path: str | None) -> str | None:
        if not images:
            return None
        if self.preferred_image_path in images:
            return self.preferred_image_path
        if poster_path in images:
            return poster_path
        return images[0]

    def _is_cancelled(self) -> bool:
        return self.isInterruptionRequested() or self.cancel_event.is_set()
