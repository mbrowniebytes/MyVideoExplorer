from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleTable:
    @staticmethod
    def get_table_qss(c: ThemeConfig) -> str:
        return f"""
             QTableView, QTableWidget {{
                 background: {c.color_background_main};
                 color: {c.color_text_primary};
                 gridline-color: {c.color_border_default};
                 border: 1px solid {c.color_border_default};
                 selection-background-color: {c.color_interaction_selected};
                 selection-color: {c.color_interaction_selected_text};
             }}
             QHeaderView::section {{
                 background: {c.color_surface_primary};
                 color: {c.color_text_primary};
                 padding: 0px;
                 border: 0;
             }}
         """

    @staticmethod
    def get_cell_label_qss(c: ThemeConfig) -> str:
        """Padding for QLabel widgets embedded in table cells."""
        return "QLabel { padding-left: 4px; padding-right: 4px; }"
