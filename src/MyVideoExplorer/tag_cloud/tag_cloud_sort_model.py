from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

TAG_CLOUD_SORT_NAME = "Name"
TAG_CLOUD_SORT_QUANTITY = "Quantity"


class TagCloudSortModel(QObject):
    changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.mode = TAG_CLOUD_SORT_NAME

    def set_mode(self, mode: str) -> None:
        if mode in (TAG_CLOUD_SORT_NAME, TAG_CLOUD_SORT_QUANTITY):
            if mode != self.mode:
                self.mode = mode
                self.changed.emit(mode)


_TAG_CLOUD_SORT_MODEL = TagCloudSortModel()


def get_tag_cloud_sort_mode() -> str:
    return _TAG_CLOUD_SORT_MODEL.mode


def set_tag_cloud_sort_mode(mode: str) -> None:
    _TAG_CLOUD_SORT_MODEL.set_mode(mode)


def connect_tag_cloud_sort_mode_changed(slot: Callable[[str], None]) -> None:
    _TAG_CLOUD_SORT_MODEL.changed.connect(slot)
