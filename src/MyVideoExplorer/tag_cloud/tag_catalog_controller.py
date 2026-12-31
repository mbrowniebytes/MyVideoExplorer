from __future__ import annotations

from collections import deque

from PySide6.QtCore import QObject, QThreadPool, Signal

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.tag_cloud.tag_catalog_background_worker import (
    _ACTIVE_TAG_CATALOG_WORKERS,
    _TagCatalogWorker,
)
from MyVideoExplorer.tag_cloud.tag_catalog_operation import TagCatalogOperation
from MyVideoExplorer.tag_cloud.tag_catalog_request import TagCatalogRequest
from MyVideoExplorer.tag_cloud.tag_catalog_result import TagCatalogResult


class TagCatalogController(QObject):
    """Coordinate catalog requests and coalesce obsolete snapshot reloads."""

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
