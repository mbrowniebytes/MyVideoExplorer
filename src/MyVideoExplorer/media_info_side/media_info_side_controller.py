from __future__ import annotations

from threading import Event

from PySide6.QtCore import QObject, QThreadPool, Signal

from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.media_info_side.media_info_side_operation import (
    MediaInfoSideOperation,
)
from MyVideoExplorer.media_info_side.media_info_side_request import (
    MediaInfoSideRequest,
)
from MyVideoExplorer.media_info_side.media_info_side_result import (
    MediaInfoSideResult,
)
from MyVideoExplorer.media_info_side.media_info_side_worker import (
    _MediaInfoSideWorker,
)


class MediaInfoSideController(QObject):
    """Serialize media-info history and tag persistence away from the GUI thread."""

    result_ready = Signal(object)

    def __init__(
        self,
        play_history: DbPlayHistory | None,
        tag_store: DbTags | None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._play_history = play_history
        self._tag_store = tag_store
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._load_cancellation: Event | None = None

    def submit(self, request: MediaInfoSideRequest) -> None:
        cancellation = None
        if request.operation is MediaInfoSideOperation.LOAD:
            if self._load_cancellation is not None:
                self._load_cancellation.set()
            cancellation = Event()
            self._load_cancellation = cancellation

        worker = _MediaInfoSideWorker(
            request,
            self._play_history,
            self._tag_store,
            cancellation,
        )
        worker.signals.completed.connect(self._publish_result)
        self._pool.start(worker)

    def _publish_result(self, result: MediaInfoSideResult) -> None:
        self.result_ready.emit(result)
