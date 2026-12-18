from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleLabel:
    @staticmethod
    def get_label_qss(c: ThemeConfig, variant: str = "default") -> str:
        color = c.color_text_primary
        weight = "normal"
        padding = "0px"
        margin = "0px"
        extra_label = ""
        extra_qss = ""

        font_size_qss = ""

        if variant == "small":
            font_size_qss = f"font-size: {c.font_size_base - 3}px;"
        elif variant == "secondary":
            color = c.color_text_secondary
        elif variant == "field_value":
            color = c.color_text_field_value
            extra_label = f"""
                border-radius: 6px;
                border-bottom: 1px solid {c.color_section_divider};
            """
        elif variant == "title":
            font_size_qss = f"font-size: {c.font_size_base + 10}px;"
            weight = "700"
            padding = "0px"
            margin = "0 0 3px 0"
            extra_label = f"""
                border-radius: 7px;
                border-bottom: 2px solid {c.color_border_default};
            """
        elif variant == "app_loading":
            font_size_qss = f"font-size: {c.font_size_base + 10}px;"
            weight = "700"
        elif variant == "group_row":
            weight = "100"
        elif variant == "nested":
            font_size_qss = f"font-size: {c.font_size_base - 1}px;"
            margin = "0 0 0 20px"
        elif variant == "help_icon":
            font_size_qss = f"font-size: {c.font_size_base - 2}px;"
            extra_label = f"""
                border-radius: 6px;
                border: 2px solid {c.color_border_icon};
            """
            extra_qss = f"""
                QLabel:hover {{
                    border: 2px solid {c.color_border_highlight};
                }}
            """
        elif variant == "meta":
            font_size_qss = f"font-size: {c.font_size_base - 4}px;"
            color = c.color_text_secondary
        font_qss = f"""
            {font_size_qss}
        """

        return f"""
             QLabel {{
                 color: {color};
                 font-weight: {weight};
                 padding: {padding};
                 margin: {margin};
                 {font_qss}
                 {extra_label}
             }}
             {extra_qss}
         """

    @staticmethod
    def get_status_label_qss(color: str) -> str:
        """Status label color (success, error, link)."""
        return f"QLabel {{ color: {color}; }}"

    @staticmethod
    def get_link_label_qss(link_color: str) -> str:
        """Underlined hyperlink label color."""
        return f"color: {link_color}; text-decoration: underline;"
