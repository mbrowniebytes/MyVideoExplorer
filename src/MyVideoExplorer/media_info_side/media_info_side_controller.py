from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.models.play_history import PlayHistory


class MediaInfoSideOperation(Enum):
    LOAD = "load"
    SAVE_PLAY_COUNT = "save_play_count"
    SAVE_LAST_PLAYED = "save_last_played"
    SAVE_TAGS = "save_tags"


@dataclass(frozen=True)
class MediaInfoSideRequest:
    operation: MediaInfoSideOperation
    generation: int
    file_path: str
    qty_played: int | None = None
    last_played: date | None = None
    tags: tuple[str, ...] | None = None
    previous_history: PlayHistory | None = None
    previous_tags: tuple[str, ...] | None = None
    assignment_tag: str | None = None


@dataclass(frozen=True)
class MediaInfoSideResult:
    request: MediaInfoSideRequest
    history: PlayHistory | None = None
    tags: tuple[str, ...] | None = None
    history_error: str | None = None
    tags_error: str | None = None
    saved: bool | None = None
    error: str | None = None


class _MediaInfoSideWorkerSignals(QObject):
    completed = Signal(object)


class _MediaInfoSideWorker(QRunnable):
    def __init__(
        self,
        request: MediaInfoSideRequest,
        play_history: DbPlayHistory | None,
        tag_store: DbTags | None,
        cancellation: Event | None,
    ) -> None:
        super().__init__()
        self.request = request
        self.play_history = play_history
        self.tag_store = tag_store
        self.cancellation = cancellation
        self.signals = _MediaInfoSideWorkerSignals()

    def run(self) -> None:
        try:
            result = self._execute()
        except Exception as error:  # noqa: BLE001 - worker boundary
            result = MediaInfoSideResult(
                request=self.request,
                error=str(error),
                saved=False
                if self.request.operation is not MediaInfoSideOperation.LOAD
                else None,
            )
        if result is not None:
            self.signals.completed.emit(result)

    def _execute(self) -> MediaInfoSideResult | None:
        operation = self.request.operation
        if operation is MediaInfoSideOperation.LOAD:
            return self._load()
        if operation in (
            MediaInfoSideOperation.SAVE_PLAY_COUNT,
            MediaInfoSideOperation.SAVE_LAST_PLAYED,
        ):
            return self._save_history()
        return self._save_tags()

    def _load(self) -> MediaInfoSideResult | None:
        if self._cancelled():
            return None
        history = None
        history_error = None
        if self.play_history is not None:
            try:
                history = self.play_history.get_history(self.request.file_path)
            except Exception as error:  # noqa: BLE001 - report independently
                history_error = str(error)
        if self._cancelled():
            return None

        tags = None
        tags_error = None
        if self.tag_store is not None:
            try:
                loaded_tags = self.tag_store.get_tags(self.request.file_path)
                tags = tuple(loaded_tags) if loaded_tags is not None else None
            except Exception as error:  # noqa: BLE001 - report independently
                tags_error = str(error)
        if self._cancelled():
            return None

        return MediaInfoSideResult(
            request=self.request,
            history=history,
            tags=tags,
            history_error=history_error,
            tags_error=tags_error,
        )

    def _save_history(self) -> MediaInfoSideResult:
        saved = False
        error_text = None
        try:
            if self.play_history is not None:
                if self.request.operation is MediaInfoSideOperation.SAVE_PLAY_COUNT:
                    saved = self.play_history.set_qty_played(
                        self.request.file_path,
                        self.request.qty_played
                        if self.request.qty_played is not None
                        else 0,
                    )
                else:
                    saved = self.play_history.set_last_played(
                        self.request.file_path, self.request.last_played
                    )
        except Exception as error:  # noqa: BLE001 - report to the view
            error_text = str(error)

        if saved:
            previous = self.request.previous_history
            history = PlayHistory(
                qty_played=(
                    self.request.qty_played
                    if self.request.operation is MediaInfoSideOperation.SAVE_PLAY_COUNT
                    and self.request.qty_played is not None
                    else previous.qty_played
                    if previous is not None
                    else 0
                ),
                last_played=(
                    self.request.last_played
                    if self.request.operation is MediaInfoSideOperation.SAVE_LAST_PLAYED
                    else previous.last_played
                    if previous is not None
                    else None
                ),
            )
            return MediaInfoSideResult(
                request=self.request, history=history, saved=True
            )

        history = self.request.previous_history
        history_error = None
        if self.play_history is not None:
            try:
                history = self.play_history.get_history(self.request.file_path)
            except Exception as error:  # noqa: BLE001 - keep the previous state
                history_error = str(error)
        return MediaInfoSideResult(
            request=self.request,
            history=history,
            history_error=history_error,
            saved=False,
            error=error_text,
        )

    def _save_tags(self) -> MediaInfoSideResult:
        saved = False
        error_text = None
        try:
            if self.tag_store is not None and self.request.tags is not None:
                saved = self.tag_store.set_tags(
                    self.request.file_path, list(self.request.tags)
                )
        except Exception as error:  # noqa: BLE001 - report to the view
            error_text = str(error)
        return MediaInfoSideResult(
            request=self.request,
            tags=self.request.tags if saved else self.request.previous_tags,
            saved=saved,
            error=error_text,
        )

    def _cancelled(self) -> bool:
        return self.cancellation is not None and self.cancellation.is_set()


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
