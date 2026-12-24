from __future__ import annotations

from functools import wraps
from typing import Any

from PySide6.QtWidgets import QWidget

from MyVideoExplorer.theme.manager import get_active_theme_manager
from MyVideoExplorer.theme.theme import APP_THEME


class ThemableMixin:
    _theme_hook_mixin = True

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        apply_theme = cls.__dict__.get("apply_theme")
        if apply_theme is None or getattr(apply_theme, "_theme_guarded", False):
            return

        @wraps(apply_theme)
        def guarded_apply_theme(self: QWidget, *args: Any, **kwargs: Any) -> Any:
            manager = get_active_theme_manager()
            if manager is None or not manager.is_refreshing:
                return APP_THEME.refresh_theme(self)
            if manager._current_hook_widget is not self:
                return None
            return apply_theme(self, *args, **kwargs)

        guarded_apply_theme.__dict__["_theme_guarded"] = True
        setattr(cls, "apply_theme", guarded_apply_theme)  # noqa: B010

    def apply_theme(self: QWidget) -> None:
        """Default implementation of theme application."""
        manager = get_active_theme_manager() or APP_THEME
        if not manager.is_refreshing:
            manager.refresh_theme(self)
