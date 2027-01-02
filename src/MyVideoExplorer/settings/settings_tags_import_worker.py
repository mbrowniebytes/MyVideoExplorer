from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.settings.tag_import_result import TagImportResult

logger = logging.getLogger(__name__)


class SettingsTagsImportWorker(QThread):
    progress = Signal(int, int, str)
    completed = Signal(object)
    cancelled = Signal()

    def __init__(
        self,
        tag_store: DbTags,
        tags_data: tuple[tuple[str, str], ...],
    ) -> None:
        super().__init__()
        self.tag_store = tag_store
        self.tags_data = tags_data

    def run(self) -> None:
        failed_tags: list[str] = []
        error_message: str | None = None
        self.progress.emit(0, max(1, len(self.tags_data)), "Saving tags...")
        try:
            existing = self.tag_store.list_tags()
            existing_map = {tag["tag"].casefold(): tag["tag"] for tag in existing}
            for index, (name, color) in enumerate(self.tags_data, start=1):
                if self.isInterruptionRequested():
                    self.cancelled.emit()
                    return
                name = name.strip()
                if not name:
                    continue
                if name.casefold() in existing_map:
                    saved = self.tag_store.set_tag_color(
                        name, color, publish_state=False
                    )
                else:
                    saved = self.tag_store.add_catalog_tag(
                        name, color, publish_state=False
                    )
                if not saved:
                    failed_tags.append(name)
                else:
                    existing_map[name.casefold()] = name
                self.progress.emit(index, max(1, len(self.tags_data)), "Saving tags...")
        except Exception as error:
            logger.exception("Tag import persistence failed")
            error_message = str(error)

        try:
            stored_tags = tuple(
                (tag["tag"], tag["color"]) for tag in self.tag_store.list_tags()
            )
        except Exception as error:
            logger.exception("Unable to read tag catalog after import")
            stored_tags = None
            if error_message is None:
                error_message = str(error)

        if self.isInterruptionRequested():
            self.cancelled.emit()
            return
        self.completed.emit(
            TagImportResult(tuple(failed_tags), stored_tags, error_message)
        )
