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
