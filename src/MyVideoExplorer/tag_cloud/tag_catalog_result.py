from __future__ import annotations

from dataclasses import dataclass

from MyVideoExplorer.tag_cloud.tag_catalog_request import TagCatalogRequest


@dataclass(frozen=True)
class TagCatalogResult:
    request: TagCatalogRequest
    tags: tuple[tuple[str, str], ...] | None
    counts: tuple[tuple[str, int], ...] | None
    saved: bool | None = None
    error: str | None = None
