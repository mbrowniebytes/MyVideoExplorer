from __future__ import annotations

from dataclasses import dataclass, field

from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab


@dataclass
class AppState:
    prior_folder: str = ""
    current_folder: str = ""
    current_file: str = ""
    current_image: str = ""
    current_tab: MediaInfoTab = MediaInfoTab.MEDIA
    root_folder: str = ""
    root_folders: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.root_folders:
            self.root_folders = []
