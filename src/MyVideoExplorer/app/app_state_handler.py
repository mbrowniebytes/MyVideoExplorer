from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMainWindow

from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


class AppStateHandler:
    def __init__(self, container: AppContainer, window: QMainWindow) -> None:
        self.container = container
        self.window = window
        self.controller = container.controller
        self._closed = False

    @staticmethod
    def _normalize_root_path(path_string: str) -> str:
        """Return a normalized directory path without resolving symlink targets."""
        return FileUtils.normalize_path(path_string)

    @classmethod
    def _collect_valid_root_paths(cls, media_configs: list[dict]) -> list[str]:
        valid_paths: list[str] = []
        seen: set[str] = set()

        for media_folder_config in media_configs:
            if not isinstance(media_folder_config, dict):
                continue
            path_value = media_folder_config.get("path", "")
            if not isinstance(path_value, str) or not path_value:
                continue
            path_string = path_value
            try:
                real_path = cls._normalize_root_path(path_string)
            except Exception:  # noqa: BLE001 - untrusted path config, skip invalid
                continue
            path_obj = Path(real_path)
            identity = FileUtils.path_identity(real_path)
            if path_obj.is_dir() and identity not in seen:
                seen.add(identity)
                valid_paths.append(real_path)

        return valid_paths

    def initialize(self) -> None:
        self.window.setUpdatesEnabled(False)
        try:
            self._initialize_app_state()
        finally:
            self.window.setUpdatesEnabled(True)

    def _initialize_app_state(self) -> None:
        media_configs = self.container.settings.settings_data_model.media_configs
        valid_paths = self._collect_valid_root_paths(media_configs)
        self.controller.set_root_folders(valid_paths)

        settings = self.container.settings.settings_data_model
        prior_folder = FileUtils.normalize_path(settings.prior_folder)
        if (
            settings.auto_select_folder == "auto_select_prior_folder"
            and prior_folder
            and Path(prior_folder).is_dir()
            and any(
                FileUtils.is_same_or_descendant(prior_folder, root_path)
                for root_path in valid_paths
            )
        ):
            self.controller.set_current_folder(prior_folder, force=True)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        errors: list[Exception] = []
        try:
            prior_folder = (
                self.controller.state.current_folder
                or self.controller.state.prior_folder
            )
            window_size = self.window.size()
            app_size = ""
            if window_size:
                app_height = window_size.height()
                app_width = window_size.width()
                app_size = f"{app_width}x{app_height}"

            window_pos = self.window.pos()
            app_pos = ""
            if window_pos:
                app_pos = f"{window_pos.x()},{window_pos.y()}"

            settings = {
                "prior_folder": prior_folder,
                "app_size": app_size,
                "app_pos": app_pos,
            }
            self.container.settings.settings_data_model.save_state(settings)
        except OSError as error:
            try:
                self.container.log_util.error(
                    f"Failed to save application state: {error}"
                )
            except Exception as log_error:  # noqa: BLE001 - quit-path error collection
                errors.append(log_error)
        except Exception as error:  # noqa: BLE001 - quit-path error collection
            errors.append(error)

        for close_action in (
            lambda: self.container.log_util.log_memory("Application closing..."),
            lambda: self.container.log_util.close(),
        ):
            try:
                close_action()
            except Exception as error:  # noqa: BLE001 - quit-path error collection
                errors.append(error)
        if errors:
            for err in errors:
                try:
                    self.container.log_util.error(
                        f"Close step failed: {type(err).__name__}: {err}"
                    )
                except Exception:  # noqa: BLE001 - quit-path logging must not raise
                    pass
            raise ExceptionGroup("Failed to close application state", errors)
