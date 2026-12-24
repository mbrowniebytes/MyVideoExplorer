from __future__ import annotations

import logging
from contextvars import ContextVar, Token
from typing import Any

import qtawesome as qta
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabBar,
    QTabWidget,
    QToolButton,
    QWidget,
)

from MyVideoExplorer.theme.models import ThemeConfig
from MyVideoExplorer.theme.style.style_app import StyleApp
from MyVideoExplorer.theme.style.style_button import StyleButton
from MyVideoExplorer.theme.style.style_checkbox import StyleCheckbox
from MyVideoExplorer.theme.style.style_combo import StyleCombo
from MyVideoExplorer.theme.style.style_list import StyleList
from MyVideoExplorer.theme.style.style_tab import StyleTab

_logger = logging.getLogger(__name__)

_ACTIVE_THEME_MANAGER: ContextVar[ThemeManager | None] = ContextVar(
    "active_theme_manager", default=None
)

# Per-manager QSS caches, keyed by (factory name, config key).
# A config key captures the dataclass values that drive QSS generation; widgets are
# re-styled only when the config actually changes, so a refresh with an unchanged
# config skips regenerating thousands of identical stylesheets.
_QSS_CONFIG_FIELDS = (
    "font_family_default",
    "font_size_base",
    "indent_indicator",
    "color_background_main",
    "color_background_section",
    "color_background_gradient",
    "color_surface_primary",
    "color_surface_alternate",
    "color_surface_disabled",
    "color_text_primary",
    "color_text_muted",
    "color_text_secondary",
    "color_text_field_value",
    "color_border_default",
    "color_border_highlight",
    "color_border_icon",
    "color_interaction_hover",
    "color_interaction_pressed",
    "color_interaction_selected",
    "color_interaction_selected_text",
    "color_interaction_pixmap",
    "color_scrollbar_background",
    "color_scrollbar_handle",
    "color_scrollbar_handle_hover",
    "color_section_divider",
    "size_border_radius_standard",
    "padding_list_item_vertical",
    "padding_list_item_horizontal",
    "margin_list_item_vertical",
    "margin_list_item_horizontal",
    "padding_button_small_v",
    "padding_button_small_h",
    "padding_button_standard_v",
    "padding_button_standard_h",
)


def _config_qss_key(config: ThemeConfig) -> tuple:
    """Hashable fingerprint of the config fields that drive QSS generation."""
    return tuple(getattr(config, field) for field in _QSS_CONFIG_FIELDS)


def get_active_theme_manager() -> ThemeManager | None:
    """Returns the manager currently applying a widget tree's theme."""
    return _ACTIVE_THEME_MANAGER.get()


class ThemeManager:
    """Orchestrates theme application and widget updates across the application."""

    def __init__(self, config: ThemeConfig):
        self.config = config
        self.app: QApplication | None = None
        self._refreshed_widgets: set[int] = set()
        self._refreshing: bool = False
        self._current_hook_widget: QWidget | None = None
        self._last_font_size: int | None = None
        self._inherited_default_font: QFont | None = None
        self._qss_cache: dict[tuple, str] = {}
        self._qss_cache_key: tuple | None = None
        self._config_fingerprint: tuple | None = None

    def _cached_qss(self, factory_name: str, factory) -> str:
        """Return QSS from cache for the current config, generating it once."""
        key = _config_qss_key(self._context_config())
        if key != self._qss_cache_key:
            self._qss_cache.clear()
            self._qss_cache_key = key
        cache_key = (factory_name,)
        cached = self._qss_cache.get(cache_key)
        if cached is None:
            cached = factory(self._context_config())
            self._qss_cache[cache_key] = cached
        return cached

    @property
    def is_refreshing(self) -> bool:
        """Indicates if a theme refresh is currently in progress."""
        return self._refreshing

    def set_application(self, app: QApplication) -> None:
        """Assigns the global application instance for stylesheet management."""
        self.app = app

    def refresh_theme(self, root_widget: QWidget | None = None) -> None:
        """
        Re-applies the theme to the entire application or a specific widget tree.
        Prevents recursion loops using a private state flag.
        """
        active_manager = get_active_theme_manager()
        if active_manager is not None and active_manager is not self:
            active_manager.refresh_theme(root_widget)
            return

        if not self.app and root_widget is None:
            return

        if self._refreshing:
            return

        self._refreshing = True
        self._refreshed_widgets.clear()
        token: Token[ThemeManager | None] = _ACTIVE_THEME_MANAGER.set(self)
        try:
            # Fingerprint of everything that drives styling: widgets stamped with
            # this fingerprint are already correctly styled and may be skipped.
            self._config_fingerprint = (
                _config_qss_key(self.config),
                self.config.font_size_base,
            )
            app = self.app or QApplication.instance()
            self._inherited_default_font = (
                app.font() if isinstance(app, QApplication) else None
            )
            # Using pixelSize ensures consistent sizing across widgets and QSS,
            # avoiding ambiguity between pointSize and pixelSize in different environments.
            font = QFont(self.config.font_family_default, self.config.font_size_base)
            font.setPixelSize(self.config.font_size_base)

            # Update global application state
            if root_widget is None:
                if self.app:
                    self.app.setFont(font)
                    app_qss = self._cached_qss("app", StyleApp.get_app_qss)
                    self.app.setStyleSheet(app_qss)
                    for widget in self.app.topLevelWidgets():
                        widget.setStyleSheet(app_qss)
                        self._refresh_recursive(widget, font, is_root=True)
            else:
                # If we're refreshing a specific widget, we don't necessarily want to
                # apply the FULL app QSS to it if it's already inherited,
                # StyleApp.get_app_qss might be too heavy for small widgets.
                # However, for now we keep existing behavior but optimized.
                root_widget.setStyleSheet(self._cached_qss("app", StyleApp.get_app_qss))
                self._refresh_recursive(root_widget, font, is_root=True)
        except Exception as e:
            _logger.exception("refresh_theme failed")
            raise RuntimeError(f"Error in refresh_theme: {e}") from e

        finally:
            self._refreshing = False
            self._refreshed_widgets.clear()
            self._current_hook_widget = None
            self._last_font_size = self.config.font_size_base
            _ACTIVE_THEME_MANAGER.reset(token)

    def _refresh_recursive(
        self, widget: QWidget, font: QFont, *, is_root: bool = False
    ) -> None:
        if not widget or id(widget) in self._refreshed_widgets:
            return

        # Fast path: a widget already styled with the current config fingerprint
        # keeps its fonts/stylesheets — its whole subtree is up to date.
        widget_fingerprint = widget.property("_theme_config_fingerprint")
        if (
            not is_root
            and widget_fingerprint is not None
            and tuple(widget_fingerprint) == self._config_fingerprint
        ):
            self._refreshed_widgets.add(id(widget))
            return

        self._refreshed_widgets.add(id(widget))
        widget.setProperty("_theme_config_fingerprint", self._config_fingerprint)
        self._apply_widget_font(widget, font, force_base=is_root)
        self.apply_standard_widget_styles(widget)

        # Visit descendants before hooks so widget-owned styles remain authoritative.
        for child in widget.findChildren(
            QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
        ):
            self._refresh_recursive(child, font)

        if self._is_custom_widget(widget) and getattr(
            type(widget), "_theme_hook_mixin", False
        ):
            theme_hook = getattr(widget, "apply_theme", None)
            if callable(theme_hook):
                self._current_hook_widget = widget
                try:
                    theme_hook()
                finally:
                    self._current_hook_widget = None

    def _apply_widget_font(
        self, widget: QWidget, base_font: QFont, *, force_base: bool
    ) -> None:
        role_delta = widget.property("_theme_font_role_delta")
        role_unit = widget.property("_theme_font_role_unit")
        last_size = widget.property("_theme_font_role_size")
        role_base = widget.property("_theme_font_role_base")
        font = QFont(widget.font())
        pixel_size = font.pixelSize()
        point_size = font.pointSizeF()
        current_size = pixel_size if pixel_size > 0 else round(point_size)
        current_unit = "pixel" if pixel_size > 0 else "point"

        if widget.testAttribute(Qt.WidgetAttribute.WA_SetFont):
            if (
                role_delta is None
                and self._inherited_default_font is not None
                and self._matches_default_font(font, self._inherited_default_font)
            ):
                widget.setFont(base_font)
                self._store_font_role(widget, 0, "pixel", self.config.font_size_base)
                return
            if role_delta is None or (
                last_size is not None and current_size != last_size
            ):
                previous_base = (
                    int(role_base)
                    if role_base is not None
                    else self._last_font_size or self.config.font_size_base
                )
                role_delta = current_size - previous_base
                role_unit = current_unit
            if role_delta is not None:
                desired_size = max(1, self.config.font_size_base + int(role_delta))
                font.setFamily(self.config.font_family_default)
                if role_unit == "point":
                    font.setPointSizeF(desired_size)
                else:
                    font.setPixelSize(desired_size)
                widget.setFont(font)
                self._store_font_role(
                    widget, int(role_delta), str(role_unit), desired_size
                )
        elif force_base:
            widget.setFont(base_font)
            self._store_font_role(widget, 0, "pixel", self.config.font_size_base)
        else:
            parent = widget.parentWidget()
            inherited_font = parent.font() if parent is not None else base_font
            widget.setFont(inherited_font)
            inherited_delta = (
                parent.property("_theme_font_role_delta") if parent is not None else 0
            )
            inherited_unit = (
                parent.property("_theme_font_role_unit")
                if parent is not None
                else "pixel"
            )
            inherited_size = (
                inherited_font.pixelSize()
                if inherited_font.pixelSize() > 0
                else round(inherited_font.pointSizeF())
            )
            self._store_font_role(
                widget,
                int(inherited_delta or 0),
                str(inherited_unit or "pixel"),
                inherited_size,
            )

    @staticmethod
    def _matches_default_font(font: QFont, default_font: QFont) -> bool:
        return (
            font.pixelSize() == default_font.pixelSize()
            and font.pointSizeF() == default_font.pointSizeF()
            and font.weight() == default_font.weight()
            and font.italic() == default_font.italic()
        )

    @staticmethod
    def _store_font_role(
        widget: QWidget, delta: int, unit: str, applied_size: int
    ) -> None:
        widget.setProperty("_theme_font_role_delta", delta)
        widget.setProperty("_theme_font_role_unit", unit)
        widget.setProperty("_theme_font_role_size", applied_size)
        widget.setProperty("_theme_font_role_base", applied_size - delta)

    def _context_config(self) -> ThemeConfig:
        manager = get_active_theme_manager()
        return manager.config if manager is not None else self.config

    def apply_standard_widget_styles(self, widget: QWidget) -> None:
        """Applies consistent styling to standard Qt widgets based on their type."""
        if isinstance(widget, QListWidget):
            self.setup_list_widget(widget)
        elif isinstance(widget, QComboBox):
            self.setup_combo_box(widget)
        elif isinstance(widget, QCheckBox):
            self.setup_checkbox(widget)
        elif isinstance(widget, QTabBar):
            self.setup_tabs(widget)
        elif isinstance(widget, QTabWidget):
            self.setup_tab_widget(widget)
        elif isinstance(widget, (QToolButton, QPushButton, QSpinBox, QRadioButton)):
            self.setup_button(widget)
        elif isinstance(widget, (QPlainTextEdit, QLineEdit)):
            self.setup_input_widget(widget)

    def _is_custom_widget(self, widget: QWidget) -> bool:
        """Checks if the widget belongs to our internal source code namespace."""
        module_name = getattr(widget.__class__, "__module__", "")
        return module_name.startswith("MyVideoExplorer.")

    def get_icon(self, name: str, **kwargs: Any) -> QIcon:
        """Safely fetch icons with a fallback to a folder icon if the name is missing."""
        try:
            return qta.icon(name, **kwargs)
        except Exception:  # noqa: BLE001 - qta raises varied errors for unknown names
            try:
                return qta.icon("fa6s.folder", **kwargs)
            except Exception:  # noqa: BLE001 - final fallback must not raise
                return QIcon()

    # Focused Widget Setup Helpers
    def setup_list_widget(self, widget: QListWidget) -> None:
        widget.setStyleSheet(self._cached_qss("list", StyleList.get_list_qss))
        widget.setAlternatingRowColors(True)

        widget.setIconSize(
            QSize(
                self._context_config().size_standard_icon,
                self._context_config().size_standard_icon,
            )
        )

    def setup_combo_box(self, widget: QComboBox) -> None:
        widget.setStyleSheet(self._cached_qss("combo", StyleCombo.get_combo_qss))

    def setup_checkbox(self, widget: QCheckBox) -> None:
        widget.setStyleSheet(
            self._cached_qss("checkbox", StyleCheckbox.get_checkbox_style)
        )
        widget.setCursor(Qt.CursorShape.PointingHandCursor)

    def setup_tabs(self, widget: QTabBar) -> None:
        widget.setStyleSheet(self._cached_qss("tabs", StyleTab.get_tabs_qss))
        widget.setCursor(Qt.CursorShape.PointingHandCursor)

    def setup_tab_widget(self, widget: QTabWidget) -> None:
        widget.setStyleSheet(self._cached_qss("tabs", StyleTab.get_tabs_qss))

    def setup_button(self, widget: QAbstractButton | QSpinBox) -> None:
        widget.setCursor(Qt.CursorShape.PointingHandCursor)
        if isinstance(widget, (QPushButton, QToolButton)):
            if widget.property("preserve_custom_style"):
                return
            # Property-driven contract: widgets opt into a QSS role explicitly.
            # objectName remains part of the QSS selector for toggle buttons.
            role = widget.property("theme_button_role")
            if role == "toggle":
                widget.setStyleSheet(
                    self._cached_qss(
                        f"toggle:{widget.objectName()}",
                        lambda c: StyleButton.get_toggle_button_qss(
                            c, widget.objectName()
                        ),
                    )
                )
                return
            if role == "small":
                widget.setStyleSheet(
                    self._cached_qss("small_button", StyleButton.get_small_button_qss)
                )
                return
            if widget.property("action_button"):
                action_style_sheet = getattr(widget, "action_style_sheet", None)
                if callable(action_style_sheet):
                    widget.setStyleSheet(action_style_sheet(self._context_config()))
                return
            widget.setStyleSheet(self._cached_qss("button", StyleButton.get_button_qss))

    def setup_input_widget(self, widget: QPlainTextEdit | QLineEdit) -> None:
        if isinstance(widget, QPlainTextEdit):
            font_size = max(1, self._context_config().font_size_base - 1)
            font = QFont(self._context_config().font_family_default, font_size)
            font.setPixelSize(font_size)
            widget.setFont(font)
            self._store_font_role(widget, -1, "pixel", font_size)
            widget.document().setDefaultFont(font)
