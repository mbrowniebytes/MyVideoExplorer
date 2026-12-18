from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig
from MyVideoExplorer.utils.ui.contrast_util import get_contrast_text_color


class StyleButton:
    @staticmethod
    def get_transparent_icon_button_qss(c: ThemeConfig, *, border: bool = True) -> str:
        border_qss = "border: 1px solid transparent;" if border else "border: none;"
        return f"""
            QToolButton {{
                background: transparent;
                {border_qss}
                padding: 2px;
            }}
        """

    @staticmethod
    def get_colored_close_icon_button_qss(text_color: str) -> str:
        return f"""
            QToolButton {{
                color: {text_color};
                background: transparent;
                border: none;
                padding: 1px;
            }}
        """

    @staticmethod
    def get_button_qss(c: ThemeConfig) -> str:
        return f"""
            QAbstractButton {{
                color: {c.color_text_primary};
                border: 2px solid {c.color_border_default};
                border-radius: {c.size_border_radius_standard}px;
                padding: {c.padding_button_standard_v}px {c.padding_button_standard_h}px;
                background: {c.color_surface_primary};
                text-align: center;
            }}
            QAbstractButton:hover {{
                background: {c.color_interaction_hover};
                border: 1px solid {c.color_interaction_selected};
            }}
            QAbstractButton:pressed {{
                background: {c.color_interaction_pressed};
            }}
            QAbstractButton:checked {{
                background: {c.color_interaction_selected};
                color: {c.color_interaction_selected_text};
                font-weight: bold;
            }}
            QAbstractButton:disabled {{
                background: {c.color_surface_disabled};
                border: 1px solid {c.color_surface_disabled};
            }}
            QPushButton {{
                text-align: center;
            }}
        """

    @staticmethod
    def get_small_button_qss(c: ThemeConfig) -> str:
        return f"""
             QAbstractButton {{
                 color: {c.color_text_primary};
                 border: 1px solid {c.color_border_default};
                 border-radius: {c.size_border_radius_standard}px;
                 padding: {c.padding_button_small_v}px {c.padding_button_small_h}px;
                 background: {c.color_surface_primary};
                 text-align: center;
             }}
             QAbstractButton:hover {{ background: {c.color_interaction_hover}; }}
             QAbstractButton:pressed {{ background: {c.color_interaction_pressed}; }}
             QAbstractButton:checked {{
                 background: {c.color_interaction_selected};
                 color: {c.color_interaction_selected_text};
             }}
         """

    @staticmethod
    def get_toggle_button_qss(c: ThemeConfig, widget_name: str) -> str:
        return f"""
            QAbstractButton#{widget_name},
            QAbstractButton#{widget_name}:hover,
            QAbstractButton#{widget_name}:pressed,
            QAbstractButton#{widget_name}:checked,
            QAbstractButton#{widget_name}:focus,
            QAbstractButton#{widget_name}:disabled,
            QToolButton#{widget_name},
            QToolButton#{widget_name}:hover,
            QToolButton#{widget_name}:pressed,
            QToolButton#{widget_name}:checked,
            QToolButton#{widget_name}:focus,
            QToolButton#{widget_name}:disabled {{
                border: none;
                outline: none;
                font-weight: normal;
            }}
            QAbstractButton#{widget_name},
            QToolButton#{widget_name} {{
                color: {c.color_text_primary};
                background: transparent;
                padding: 0 4px;
                font-size: {max(1, c.font_size_base - 6)}px;
                font-weight: normal;
            }}
            QToolButton#{widget_name}:hover {{
                color: {c.color_text_primary};
                background: {c.color_interaction_hover};
            }}
            QToolButton#{widget_name}:checked {{
                color: {c.color_text_primary};
                background: transparent;
                padding: 0 4px;
                font-size: {max(1, c.font_size_base - 6)}px;
                border: none;
            }}
            QToolButton#{widget_name}:checked:hover {{
                color: {c.color_text_primary};
                background: {c.color_interaction_hover};
            }}
        """

    @staticmethod
    def get_button_highlight_qss(c: ThemeConfig) -> str:
        return f"""
             QAbstractButton {{
                 border: 4px solid {c.color_border_highlight};
             }}
         """

    @staticmethod
    def get_colored_button_qss(
        color: str,
        *,
        radius: int = 4,
        padding: str = "2px 6px",
        border: bool = False,
        bold: bool = True,
    ) -> str:
        """Colored chip/button filled with a tag color and contrast text."""
        border_qss = f"border: 1px solid {color};" if border else "border: 0;"
        return f"""
            QToolButton {{
                color: {get_contrast_text_color(color)};
                background-color: {color};
                border-radius: {radius}px;
                padding: {padding};
                font-weight: {"bold" if bold else "normal"};
                {border_qss}
            }}
        """

    @staticmethod
    def get_colored_button_remove_qss(text_color: str) -> str:
        """Transparent remove/remove-x button styled for a colored chip."""
        return f"""
            QToolButton {{
                color: {text_color};
                background: transparent;
                border: none;
                font-weight: bold;
                padding: 0 2px;
            }}
        """
