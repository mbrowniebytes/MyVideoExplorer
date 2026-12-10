from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QObject

from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.app.app_state import AppState
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil


class AppController(QObject):
    """
    Single source of truth for app state.
    Emits specific signals so subscribers only react to what changed.
    """

    def __init__(self, log_util: LogUtil, signals: SignalRegistry) -> None:
        super().__init__()
        self.log_util = log_util
        self.signals = signals
        self.state = AppState()
        self.log_util.debug(f"__init__ {self.__class__.__name__}")

    @staticmethod
    def _normalize_folder_paths(
        folder_paths: Iterable[str] | None,
    ) -> list[str]:
        """Normalize path input to a list of unique, non-empty folder paths."""
        if folder_paths is None:
            return []

        normalized: list[str] = []
        seen: set[str] = set()
        for folder_path in folder_paths:
            if not isinstance(folder_path, str):
                continue
            candidate = folder_path
            if not candidate:
                continue
            canonical = FileUtils.normalize_path(candidate)
            identity = FileUtils.path_identity(canonical)
            if identity in seen:
                continue
            seen.add(identity)
            normalized.append(canonical)
        return normalized

    def _emit_signal(self, signal_name: str, value: object) -> None:
        self.signals.emit_payload(signal_name, value, self.__class__.__name__)

    def set_root_folders(self, folder_paths: Iterable[str] | None) -> None:
        """Replace the root-folder collection with normalized unique paths."""
        valid_paths = self._normalize_folder_paths(folder_paths)
        self.log_util.debug(
            "Updating root folders",
            extra_info={"root_folders": valid_paths},
        )

        # Update state
        self.state.root_folders = valid_paths
        self.state.root_folder = valid_paths[0] if valid_paths else ""

        # Reset selection state when roots change
        self.state.prior_folder = self.state.current_folder
        self.state.current_folder = self.state.root_folder
        self.state.current_file = ""
        self.state.current_image = ""

        self._emit_signal("root_folders_changed", valid_paths)
        if self.state.root_folder:
            self._emit_signal("root_folder_changed", self.state.root_folder)
        self.log_util.debug(f"root_folders_changed emitted for: {valid_paths}")

    def set_current_folder(self, folder_path: str, force: bool = False) -> None:
        if not force and self.state.current_folder == folder_path:
            return
        self.state.prior_folder = self.state.current_folder
        self.state.current_folder = folder_path
        self.state.current_file = ""
        self.state.current_image = ""
        self._emit_signal("selected_folder_changed", folder_path)
        self.log_util.debug(f"selected_folder_changed emitted for: {folder_path}")

    def set_current_file(self, file_path: str) -> None:
        self.log_util.debug(f"Attempting to set file: {file_path}")
        if self.state.current_file == file_path:
            return
        self.state.current_file = file_path
        self._emit_signal("file_changed", file_path)
        self.log_util.debug(f"file_changed emitted for: {file_path}")

    def set_current_image(self, image_path: str) -> None:
        if self.state.current_image == image_path:
            return
        self.state.current_image = image_path
        self._emit_signal("image_changed", image_path)
        self.log_util.debug(f"image_changed emitted for: {image_path}")

    def set_current_tab(self, tab_id: MediaInfoTab) -> None:
        if self.state.current_tab == tab_id:
            return
        self.state.current_tab = tab_id
        self._emit_signal("tab_changed", tab_id)

    def emit_current_selection(self) -> None:
        if self.state.current_folder:
            self._emit_signal("selected_folder_changed", self.state.current_folder)
            self.log_util.debug(
                f"selected_folder_changed emitted for: {self.state.current_folder}"
            )
        if self.state.current_file:
            self._emit_signal("file_changed", self.state.current_file)
            self.log_util.debug(f"file_changed emitted for: {self.state.current_file}")
