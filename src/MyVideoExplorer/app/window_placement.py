"""Window size/position policy, extracted from the composition root.

Owns parsing and applying launch-time window geometry ('app_size_*',
'app_pos_*' settings values) so `AppContainer` stays composition-only.
"""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMainWindow

from MyVideoExplorer.utils.logging.log_util import LogUtil

DEFAULT_WINDOW_SIZE = (1200, 700)
MIN_WINDOW_SIZE = (1000, 500)


class WindowPlacement:
    """Applies launch size/position policy to the main window."""

    def __init__(
        self,
        *,
        settings_data_model_getter,
        log_util: LogUtil,
    ) -> None:
        # Callable returning the settings data model, so we always read live state.
        self._get_data_model = settings_data_model_getter
        self._log = log_util

    @staticmethod
    def parse_window_size(value: str) -> tuple[int, int] | None:
        """Parse sizes like '1600x900' or names like 'app_size_1600x900'.

        Returns (width, height) or None on failure.
        """
        if not value or "x" not in value:
            return None

        # Allow values that include a prefix such as 'app_size_1600x900'
        if value.startswith("app_size_"):
            value = value.split("app_size_", 1)[1]

        try:
            width, height = map(int, value.split("x", 1))
        except ValueError:
            return None
        return width, height

    def apply_window_size(self, window: QMainWindow, launch_size: str) -> None:
        if launch_size == "app_size_maximized":
            window.showMaximized()
            return

        if launch_size == "app_size_last" and self._get_data_model().app_size:
            launch_size = self._get_data_model().app_size

        parsed_size = self.parse_window_size(launch_size)
        if parsed_size is not None:
            width, height = parsed_size
            width = max(width, MIN_WINDOW_SIZE[0])
            height = max(height, MIN_WINDOW_SIZE[1])
            self._log.info(
                "Applying window size",
                extra_info={"width": width, "height": height},
            )
            window.resize(width, height)
            return

        window.resize(*DEFAULT_WINDOW_SIZE)

    def apply_window_position(self, window: QMainWindow, launch_pos: str) -> None:
        if launch_pos == "app_pos_last" and self._get_data_model().app_pos:
            app_pos_coords = self._get_data_model().app_pos
            if app_pos_coords and "," in app_pos_coords:
                try:
                    x, y = map(int, app_pos_coords.split(",", 1))
                    window.move(x, y)
                except ValueError:
                    pass
                return

        if not launch_pos.startswith("app_pos_center"):
            return

        screen = QGuiApplication.primaryScreen().availableGeometry()
        window_geo = window.frameGeometry()

        if launch_pos == "app_pos_center_center":
            x = screen.left() + (screen.width() - window_geo.width()) // 2
            y = screen.top() + (screen.height() - window_geo.height()) // 2
            window.move(x, y)
        elif launch_pos == "app_pos_center_bottom":
            x = screen.left() + (screen.width() - window_geo.width()) // 2
            y = screen.top() + screen.height() - window_geo.height()
            window.move(x, y)
        elif launch_pos == "app_pos_center_top":
            x = screen.left() + (screen.width() - window_geo.width()) // 2
            y = screen.top()
            window.move(x, y)

    def resize_window(
        self,
        window: QMainWindow | None,
        app_size: str = "",
        app_pos: str = "",
        apply_resize: bool = True,
    ) -> QMainWindow | None:
        """Apply launch size/position. Returns the window it was applied to."""
        if not window:
            self._log.warning("resize_window called without a window object")
            return None

        if apply_resize:
            launch_size = self._get_data_model().launch_app_size
            if app_size:
                launch_size = app_size
            self.apply_window_size(window, launch_size)

        launch_pos = self._get_data_model().launch_app_pos
        if app_pos:
            launch_pos = app_pos
        self.apply_window_position(window, launch_pos)
        return window
