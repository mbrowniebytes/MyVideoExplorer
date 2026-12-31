from __future__ import annotations

from typing import Protocol

from MyVideoExplorer.media_nav_search.media_nav_search_settings_data import (
    SearchSettingsDataProtocol,
)
from MyVideoExplorer.media_nav_search.media_nav_search_tag_store import (
    SearchTagStoreProtocol,
)


class SearchSettingsProtocol(Protocol):
    @property
    def settings_data_model(self) -> SearchSettingsDataProtocol: ...

    @property
    def tag_store(self) -> SearchTagStoreProtocol | None: ...
