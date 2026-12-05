from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleCombo:
    @staticmethod
    def get_combo_qss(c: ThemeConfig) -> str:
        return f"""
            QComboBox {{
                background: {c.color_surface_primary};
                color: {c.color_text_primary};
                border: 1px solid {c.color_border_default};
                border-radius: {c.size_border_radius_standard}px;
                padding: 2px 4px;
            }}
            QComboBox QAbstractItemView {{
                background: {c.color_surface_primary};
                selection-background-color: {c.color_interaction_selected};
                border: 1px solid {c.color_border_default};
            }}
        """
