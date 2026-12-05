from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleList:
    @staticmethod
    def get_list_qss(c: ThemeConfig) -> str:
        return f"""
            QListWidget {{
                background: {c.color_background_main};
                color: {c.color_text_primary};
                border: 1px solid {c.color_border_default};
                border-radius: {c.size_border_radius_standard}px;
                outline: 0;
            }}
            QListWidget::item {{
                padding: {c.padding_list_item_vertical}px {c.padding_list_item_horizontal}px;
                margin: {c.margin_list_item_vertical}px {c.margin_list_item_horizontal}px;
                border-radius: {max(0, c.size_border_radius_standard - 2)}px;
            }}
            QListWidget::item:alternate {{
                background: {c.color_surface_alternate};
            }}
            QListWidget::item:selected {{
                background: {c.color_interaction_selected};
                color: {c.color_interaction_selected_text};
            }}
            QListWidget::item:hover {{
                background: {c.color_interaction_hover};
            }}
            QListWidget::item:selected:hover {{
                background: {c.color_interaction_selected};
            }}
            QListWidget QScrollBar:horizontal {{
                border: none;
                background: {c.color_scrollbar_background};
                margin: 1px;
                height: 14px;
            }}
            QListWidget QScrollBar::handle:horizontal {{
                background: {c.color_scrollbar_handle};
                border-radius: 7px;
                min-width: 30px;
                border: 2px solid {c.color_border_default};
                margin: 2px;
            }}
            QListWidget QScrollBar::handle:horizontal:hover {{
                background: {c.color_scrollbar_handle_hover};
            }}
        """
