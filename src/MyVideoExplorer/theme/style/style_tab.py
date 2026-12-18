from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleTab:
    @staticmethod
    def get_tabs_qss(c: ThemeConfig) -> str:
        return f"""
            QTabWidget::pane {{
                border: 1px solid {c.color_border_default};
                border-top: 0;
                background: {c.color_background_main};
            }}
            QTabBar::tab {{
                font-size: {c.font_size_base - 2}px;
                padding: 4px 10px;
                border-top-left-radius: {c.size_border_radius_standard}px;
                border-top-right-radius: {c.size_border_radius_standard}px;
                background: {c.color_surface_primary};
                color: {c.color_text_primary};
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background: {c.color_interaction_selected};
                color: {c.color_interaction_selected_text};
            }}
             QTabBar::tab:disabled {{
                 background: transparent;
                 color: transparent;
                 border: none;
             }}
        """
