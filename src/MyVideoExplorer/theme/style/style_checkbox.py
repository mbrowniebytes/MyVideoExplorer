from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleCheckbox:
    @staticmethod
    def get_checkbox_style(c: ThemeConfig) -> str:
        return f"""
            QCheckBox::indicator {{
                subcontrol-position: left top;
                background-color: {c.color_background_main};
                border-radius: 2px;
                border-style: solid;
                border-width: 2px;
                border-color: {c.color_border_default};
            }}
            QCheckBox::indicator:checked {{
                background-color: {c.color_interaction_selected};
                border-color: {c.color_interaction_selected};
            }}
            QCheckBox::indicator:disabled {{
                background-color: {c.color_surface_disabled};
                border-color: {c.color_text_muted};
            }}
         """

    @staticmethod
    def get_disabled_checkbox_qss(c: ThemeConfig) -> str:
        """Explicit disabled-state colors for a checkbox forced into disabled look."""
        return f"""
            QCheckBox:disabled {{ color: {c.color_text_secondary}; }}
            QCheckBox::indicator:disabled {{
                background-color: {c.color_surface_disabled};
                border: 1px solid {c.color_surface_disabled};
            }}
            QCheckBox::indicator:checked:disabled {{
                background-color: {c.color_surface_disabled};
            }}
        """

    @staticmethod
    def get_radio_indicator_qss(c: ThemeConfig) -> str:
        """Round radio indicator sized and colored like the default checkbox style."""
        return f"""
            QRadioButton::indicator {{
                width: 14px;
                height: 14px;
                border: 2px solid {c.color_border_default};
                border-radius: 8px;
                background-color: {c.color_surface_primary};
            }}
            QRadioButton::indicator:checked {{
                border-color: {c.color_interaction_selected};
                background-color: {c.color_interaction_selected};
            }}
        """
