from __future__ import annotations

from MyVideoExplorer.theme.models import ThemeConfig


class StyleProgressBar:
    @staticmethod
    def get_transparent_progress_bar_qss(c: ThemeConfig) -> str:
        return f"""
            QProgressBar {{
                background: transparent;
                border: none;
            }}
            QProgressBar::chunk {{
                background: {c.color_border_default};
            }}
        """

    @staticmethod
    def get_progress_bar_qss(c: ThemeConfig, active: bool = True) -> str:
        if active:
            return f"""
                QProgressBar {{
                    border: 1px solid {c.color_border_default};
                    background: {c.color_background_main};
                    border-radius: 7px;
                }}
                QProgressBar::chunk {{
                    background: {c.color_border_default};
                    border-radius: 3px;
                }}
            """
        return """
                QProgressBar {
                    border: none;
                    background: transparent;
                }
                QProgressBar::chunk {
                    background: transparent;
                }
            """

    @staticmethod
    def get_error_progress_bar_qss(c: ThemeConfig) -> str:
        """Progress bar shown when a scan stalls or fails."""
        return f"""
            QProgressBar {{
                color: {c.color_progress_error_text};
                background: {c.color_progress_error_background};
                border: 1px solid {c.color_progress_error_border};
            }}
            QProgressBar::chunk {{
                background: {c.color_progress_error_chunk};
            }}
        """
