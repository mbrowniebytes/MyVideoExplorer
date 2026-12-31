from __future__ import annotations

import logging

from PySide6.QtCore import QRunnable

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.tag_cloud.tag_catalog_operation import TagCatalogOperation
from MyVideoExplorer.tag_cloud.tag_catalog_request import TagCatalogRequest
from MyVideoExplorer.tag_cloud.tag_catalog_result import TagCatalogResult
from MyVideoExplorer.tag_cloud.tag_catalog_worker_signals import (
    _TagCatalogWorkerSignals,
)

logger = logging.getLogger(__name__)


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


_ACTIVE_TAG_CATALOG_WORKERS: set[_TagCatalogWorker] = set()
