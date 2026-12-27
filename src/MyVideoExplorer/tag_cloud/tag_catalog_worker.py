from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from MyVideoExplorer.db.db_tags import DbTags

logger = logging.getLogger(__name__)
_ACTIVE_TAG_CATALOG_WORKERS: set[_TagCatalogWorker] = set()


class TagCatalogOperation(Enum):
    LOAD = "load"
    ADD = "add"
    SET_COLOR = "set_color"
    RENAME = "rename"
    DELETE = "delete"


@dataclass(frozen=True)
class TagCatalogRequest:
    operation: TagCatalogOperation
    generation: int
    tag: str | None = None
    new_tag: str | None = None
    color: str = "#808080"
    preserve_editor: bool = True
    refresh_catalog: bool = True


@dataclass(frozen=True)
class TagCatalogResult:
    request: TagCatalogRequest
    tags: tuple[tuple[str, str], ...] | None
    counts: tuple[tuple[str, int], ...] | None
    saved: bool | None = None
    error: str | None = None


class _TagCatalogWorkerSignals(QObject):
    completed = Signal(object)


class _TagCatalogWorker(QRunnable):
    def __init__(self, tag_store: DbTags, request: TagCatalogRequest) -> None:
        super().__init__()
        self.tag_store = tag_store
        self.request = request
        self.signals = _TagCatalogWorkerSignals()

    def run(self) -> None:
        saved = None
        error_text = None
        try:
            saved = self._mutate()
        except Exception as error:
            logger.exception("Tag catalog mutation failed")
            error_text = str(error)

        tags = None
        counts = None
        if (
            self.request.operation is not TagCatalogOperation.LOAD
            or self.request.refresh_catalog
        ):
            try:
                tags = tuple(
                    (item["tag"], item.get("color", "#808080"))
                    for item in self.tag_store.list_tags()
                )
            except Exception as error:
                logger.exception("Could not load tag catalog after its operation")
                error_text = f"{error_text}; {error}" if error_text else str(error)
        try:
            counts = tuple(sorted(self.tag_store.get_tag_counts().items()))
        except Exception as error:
            logger.exception("Could not load tag counts after tag catalog operation")
            error_text = f"{error_text}; {error}" if error_text else str(error)
        result = TagCatalogResult(
            request=self.request,
            tags=tags,
            counts=counts,
            saved=saved,
            error=error_text,
        )
        try:
            self.signals.completed.emit(result)
        finally:
            _ACTIVE_TAG_CATALOG_WORKERS.discard(self)

    def _mutate(self) -> bool | None:
        request = self.request
        if request.operation is TagCatalogOperation.LOAD:
            return None
        if request.operation is TagCatalogOperation.ADD:
            return self.tag_store.add_catalog_tag(
                request.tag or "", request.color, publish_state=False
            )
        if request.operation is TagCatalogOperation.SET_COLOR:
            return self.tag_store.set_tag_color(
                request.tag or "", request.color, publish_state=False
            )
        if request.operation is TagCatalogOperation.RENAME:
            return self.tag_store.update_catalog_tag(
                request.tag or "",
                request.new_tag or "",
                request.color,
                publish_state=False,
            )
        return self.tag_store.delete_catalog_tag(request.tag or "", publish_state=False)


class TagCatalogController(QObject):
    """Serialize tag catalog requests and coalesce obsolete snapshot reloads."""

    result_ready = Signal(object)

    def __init__(self, tag_store: DbTags, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tag_store = tag_store
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._generation = 0
        self._active_worker: _TagCatalogWorker | None = None
        self._pending_requests: deque[TagCatalogRequest] = deque()

    @property
    def generation(self) -> int:
        return self._generation

    def request_load(
        self, *, preserve_editor: bool = True, refresh_catalog: bool = True
    ) -> int:
        return self._submit(
            TagCatalogOperation.LOAD,
            preserve_editor=preserve_editor,
            refresh_catalog=refresh_catalog,
        )

    def add_tag(self, tag: str, color: str = "#808080") -> int:
        return self._submit(TagCatalogOperation.ADD, tag=tag, color=color)

    def set_color(self, tag: str, color: str) -> int:
        return self._submit(TagCatalogOperation.SET_COLOR, tag=tag, color=color)

    def rename_tag(self, old_tag: str, new_tag: str, color: str) -> int:
        return self._submit(
            TagCatalogOperation.RENAME,
            tag=old_tag,
            new_tag=new_tag,
            color=color,
        )

    def delete_tag(self, tag: str) -> int:
        return self._submit(TagCatalogOperation.DELETE, tag=tag)

    def _submit(
        self,
        operation: TagCatalogOperation,
        *,
        tag: str | None = None,
        new_tag: str | None = None,
        color: str = "#808080",
        preserve_editor: bool = True,
        refresh_catalog: bool = True,
    ) -> int:
        self._generation += 1
        request = TagCatalogRequest(
            operation=operation,
            generation=self._generation,
            tag=tag,
            new_tag=new_tag,
            color=color,
            preserve_editor=preserve_editor,
            refresh_catalog=refresh_catalog,
        )
        if operation is TagCatalogOperation.LOAD:
            refresh_catalog = refresh_catalog or any(
                queued.refresh_catalog
                for queued in self._pending_requests
                if queued.operation is TagCatalogOperation.LOAD
            )
            if (
                self._active_worker is not None
                and self._active_worker.request.operation is TagCatalogOperation.LOAD
                and self._active_worker.request.refresh_catalog
            ):
                refresh_catalog = True
            request = TagCatalogRequest(
                operation=operation,
                generation=request.generation,
                tag=request.tag,
                new_tag=request.new_tag,
                color=request.color,
                preserve_editor=request.preserve_editor,
                refresh_catalog=refresh_catalog,
            )
            self._pending_requests = deque(
                queued
                for queued in self._pending_requests
                if queued.operation is not TagCatalogOperation.LOAD
            )
        self._pending_requests.append(request)
        self._start_next()
        return request.generation

    def _start_next(self) -> None:
        if self._active_worker is not None or not self._pending_requests:
            return
        request = self._pending_requests.popleft()
        worker = _TagCatalogWorker(self._tag_store, request)
        worker.signals.completed.connect(self._on_worker_completed)
        self._active_worker = worker
        _ACTIVE_TAG_CATALOG_WORKERS.add(worker)
        self._pool.start(worker)

    def _on_worker_completed(self, result: TagCatalogResult) -> None:
        self._active_worker = None
        self.result_ready.emit(result)
        self._start_next()
