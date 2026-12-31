from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.tag_cloud.tag_catalog_operation import TagCatalogOperation


@dataclass(frozen=True)
class TagCatalogRequest:
    operation: TagCatalogOperation
    generation: int
    tag: str | None = None
    new_tag: str | None = None
    color: str = "#808080"
    preserve_editor: bool = True
    refresh_catalog: bool = True
