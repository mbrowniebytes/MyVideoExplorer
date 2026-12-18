from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleLayout:
    @staticmethod
    def get_splitter_qss(c: ThemeConfig) -> str:
        return f"""
            QSplitter::handle {{
                background-color: {c.color_splitter_handle};
            }}
            QSplitter::handle:horizontal {{
                width: {c.size_splitter_handle_width}px;
            }}
            QSplitter::handle:vertical {{
                height: {c.size_splitter_handle_width + 1}px;
            }}
        """

    @staticmethod
    def get_media_section_container_qss(c: ThemeConfig) -> str:
        return f"""
            #media_section_container {{
                border-radius: 7px;
                background-color: {c.color_background_section};
                padding: 2px;
            }}
        """

    @staticmethod
    def get_bottom_border_qss(c: ThemeConfig) -> str:
        return f"""
             QFrame {{
                 border-bottom: 1px solid {c.color_section_divider};
             }}
        """

    @staticmethod
    def get_separator_line_qss(c: ThemeConfig) -> str:
        return f"""
            QFrame {{
                border: 1px solid {c.color_section_divider};
            }}
        """

    @staticmethod
    def get_settings_media_folder_browser_section_qss(c: ThemeConfig) -> str:
        return f"""
             SettingsMediaFolderBrowserSection {{
                 border-bottom: 4px inset {c.settings_media_folder_browser_section_divider};
                 border-radius: 7px;
                 padding: 2px 0 2px 0;
                 margin: 2px 0 6px 0;
             }}
        """

    @staticmethod
    def get_colored_chip_qss(color: str, *, radius: int = 4) -> str:
        """Colored container chip (QWidget) with contrast text for children."""
        from MyVideoExplorer.utils.ui.contrast_util import get_contrast_text_color

        return f"""
            QWidget {{
                color: {get_contrast_text_color(color)};
                background-color: {color};
                border-radius: {radius}px;
            }}
        """

    @staticmethod
    def get_neutral_chip_qss(*, radius: int = 4) -> str:
        """Unselected chip container with a neutral palette border."""
        return f"""
            QWidget {{
                border: 1px solid palette(mid);
                border-radius: {radius}px;
            }}
        """

    @staticmethod
    def get_neutral_chip_button_qss(*, radius: int = 4) -> str:
        """Unselected chip tool button with a neutral palette border."""
        return f"""
            QToolButton {{
                border: 1px solid palette(mid);
                border-radius: {radius}px;
                padding: 2px 6px;
            }}
        """

    @staticmethod
    def get_group_separator_qss(c: ThemeConfig) -> str:
        """Thin horizontal divider indented to align with settings group rows."""
        return f"""
            QFrame {{
                background-color: {c.color_border_default};
                margin-left: 150px;
            }}
        """
