from __future__ import annotations

from enum import Enum


class TagCatalogOperation(Enum):
    LOAD = "load"
    ADD = "add"
    SET_COLOR = "set_color"
    RENAME = "rename"
    DELETE = "delete"
