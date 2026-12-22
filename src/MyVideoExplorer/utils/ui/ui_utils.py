from __future__ import annotations

from PySide6.QtWidgets import QLayout, QLineEdit, QVBoxLayout, QWidget

from MyVideoExplorer.theme.theme import APP_THEME


class UIUtils:
    def set_error_border(self, widget: QLineEdit, enabled: bool) -> None:
        """Apply or remove the shared validation border without losing local styles."""
        original_style_property = "_ui_utils_validation_original_style"
        style_saved_property = "_ui_utils_validation_style_saved"
        widget.setProperty("validation_error", enabled)

        if enabled:
            if not widget.property(style_saved_property):
                widget.setProperty(original_style_property, widget.styleSheet())
                widget.setProperty(style_saved_property, True)
            original_style = str(widget.property(original_style_property) or "")
            error_style = (
                "QLineEdit { border: 2px solid "
                f"{APP_THEME.config.color_input_error_border}; }}"
            )
            widget.setStyleSheet(
                f"{original_style}\n{error_style}" if original_style else error_style
            )
            return

        if widget.property(style_saved_property):
            original_style = str(widget.property(original_style_property) or "")
            widget.setStyleSheet(original_style)
            widget.setProperty(original_style_property, None)
            widget.setProperty(style_saved_property, False)

    def apply_compact_layout(
        self, widget: QWidget, layout_type: type[QLayout] = QVBoxLayout
    ) -> QLayout:
        """Creates and sets a layout with 0 margins and 0 spacing."""
        if widget.layout() is not None:
            raise RuntimeError(
                "Widget already has a layout. Clear it first or use clear_self_layout()."
            )

        layout = layout_type(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        widget.setLayout(layout)
        return layout

    def clear_layout(self, layout: QLayout | None) -> None:
        """Utility to safely clear all widgets and sub-layouts from a layout."""
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget:
                widget.deleteLater()
            elif item.layout():
                self.clear_layout(item.layout())

    def clear_self_layout(self, widget: QWidget) -> None:
        """Convenience method to clear the widget's own layout."""
        self.clear_layout(widget.layout())
