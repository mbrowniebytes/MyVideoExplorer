from __future__ import annotations

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTabBar,
    QToolButton,
    QWidget,
)

from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.theme.manager import get_active_theme_manager
from MyVideoExplorer.theme.models import ThemeConfig
from MyVideoExplorer.theme.style.style_checkbox import StyleCheckbox
from MyVideoExplorer.theme.style.style_list import StyleList
from MyVideoExplorer.theme.style.style_tab import StyleTab
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import Theme


class _SettingsThemeProbe(SettingsBaseTab):
    __module__ = "MyVideoExplorer.settings.test_theme"

    def reset_settings(self) -> None:
        pass


class _ThemeHookProbe(QWidget, ThemableMixin):
    __module__ = "MyVideoExplorer.theme.test_theme"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.hook_count = 0
        self.child_probe: _ThemeHookProbe | None = None
        self.nested_theme: Theme | None = None
        self.raise_on_theme = False

    def apply_theme(self) -> None:
        self.hook_count += 1
        if self.raise_on_theme:
            raise ValueError("hook failed")
        if self.child_probe is not None:
            self.child_probe.apply_theme()
        if self.nested_theme is not None:
            self.nested_theme.refresh_theme(self.child_probe or self)
        self.setStyleSheet(Theme().button_qss())
        super().apply_theme()


class _UnmarkedThemeHookProbe(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.hook_count = 0

    def apply_theme(self) -> None:
        self.hook_count += 1


class _SectionThemeProbe(QWidget, ThemableMixin):
    __module__ = "MyVideoExplorer.theme.test_theme"

    def apply_theme(self) -> None:
        self.setStyleSheet(Theme().settings_media_folder_browser_section_qss())
        super().apply_theme()


class TestTheme:
    @pytest.fixture
    def theme(self):
        return Theme()

    def test_splitter_style_should_use_wider_lighter_handle(self, theme):
        qss = theme.splitter_qss()

        assert "background-color: #777777;" in qss
        assert "width: 3px;" in qss

    def test_app_qss_should_include_background_and_font(self, theme):
        qss = theme.app_qss()
        assert "background: #111111" in qss
        assert "QToolTip" in qss
        # QWidget font size is handled via setFont, not QSS
        assert f"font-family: {theme.font_family}" in qss

    def test_button_qss_should_include_surface_color(self, theme):
        qss = theme.button_qss()
        assert "QAbstractButton" in qss
        # Buttons use surface_color
        assert theme.surface_color in qss

    def test_setup_list_widget_should_set_icon_size_and_style(self, theme, qtbot):
        lw = QListWidget()
        qtbot.addWidget(lw)
        theme.setup_list_widget(lw)

        # Verify icon size is set
        assert lw.iconSize() == QSize(theme.icon_size, theme.icon_size)
        assert lw.styleSheet() != ""

    def test_setup_interactive_widgets_uses_pointing_hand_cursor(self, theme, qtbot):
        widgets = [
            (QPushButton(), theme.setup_button),
            (QRadioButton(), theme.setup_button),
            (QCheckBox(), theme.setup_checkbox),
            (QTabBar(), theme.setup_tabs),
        ]
        for widget, setup in widgets:
            qtbot.addWidget(widget)
            setup(widget)
            assert widget.cursor().shape() == Qt.CursorShape.PointingHandCursor

    @pytest.mark.parametrize(
        ("role", "object_name", "expect_borderless"),
        [
            ("toggle", "meta_column_toggle", True),
            ("toggle", "nfo_column_toggle", True),
            ("small", "", False),
        ],
    )
    def test_theme_button_role_should_drive_toggle_qss_and_border(
        self, theme, qtbot, role, object_name, expect_borderless
    ):
        button = QToolButton()
        button.setObjectName(object_name)
        button.setProperty("theme_button_role", role)
        qtbot.addWidget(button)

        theme.setup_button(button)

        style = button.styleSheet()
        assert ("border: none" in style) is expect_borderless
        if expect_borderless:
            assert "border: 2px solid" not in style

    def test_refresh_theme_should_update_app_stylesheet_and_fonts(self, theme, qtbot):
        import sys
        from typing import cast

        from PySide6.QtWidgets import QApplication, QLabel, QMainWindow

        qapp = cast(QApplication, QApplication.instance() or QApplication(sys.argv))
        original_font = QFont(qapp.font())
        original_stylesheet = qapp.styleSheet()
        original_theme_app = theme.app
        theme.app = qapp

        # Use QMainWindow as root, as it is a common root in real app
        window = QMainWindow()
        label = QLabel("Test", window)
        qtbot.addWidget(window)

        try:
            theme.font_size = 20
            theme.refresh_theme()  # Refresh entire app

            # QApplication stylesheet should be updated (background etc)
            assert "background: #111111" in qapp.styleSheet()

            # Labels inherit the base font while explicit small roles are retained.
            assert window.font().pixelSize() == 20
            assert label.font().pixelSize() == 20
            small_font = QLineEdit(window)
            small_font.setFont(QFont("Lato", 12))
            theme.refresh_theme()
            assert small_font.font().pointSize() == 12

            theme.font_size = 22
            theme.refresh_theme()
            assert label.font().pixelSize() == 22
            assert small_font.font().pointSize() == 14
        finally:
            qapp.setFont(original_font)
            qapp.setStyleSheet(original_stylesheet)
            theme.app = original_theme_app

    def test_refresh_theme_should_preserve_relative_fonts_and_dirty_styles(self, qtbot):
        theme = Theme(ThemeConfig(font_size_base=24))
        tab = _SettingsThemeProbe()
        qtbot.addWidget(tab)
        tab.save_btn = QPushButton("Save", tab)
        tab.is_dirty = True
        line_edit = QLineEdit(tab)
        line_edit.setFont(QFont("Lato", 11))
        original_size = line_edit.font().pointSize()

        theme.refresh_theme(tab)

        assert line_edit.font().pointSize() == original_size
        assert theme.config.color_border_highlight in tab.save_btn.styleSheet()

        theme.font_size = 28
        theme.refresh_theme(tab)

        assert line_edit.font().pointSize() == original_size + 4
        assert theme.config.color_border_highlight in tab.save_btn.styleSheet()

    def test_refresh_theme_should_use_one_context_and_visit_hooks_once(self, qtbot):
        config = ThemeConfig(
            color_surface_primary="#123456",
            color_background_main="#234567",
            font_size_base=22,
        )
        theme = Theme(config)
        parent = _ThemeHookProbe()
        child = _ThemeHookProbe(parent)
        parent.child_probe = child
        parent.nested_theme = Theme(ThemeConfig(color_surface_primary="#fedcba"))
        qtbot.addWidget(parent)

        theme.refresh_theme(parent)

        assert parent.hook_count == 1
        assert child.hook_count == 1
        assert "#123456" in child.styleSheet()
        assert "#123456" in parent.styleSheet()
        assert Theme().config.color_surface_primary != "#123456"
        assert "#fedcba" not in child.styleSheet()

    def test_refresh_theme_should_skip_unmarked_custom_hooks(self, qtbot):
        theme = Theme()
        widget = _UnmarkedThemeHookProbe()
        qtbot.addWidget(widget)

        theme.refresh_theme(widget)

        assert widget.hook_count == 0

    def test_failed_hook_should_restore_theme_context_and_allow_retry(self, qtbot):
        theme = Theme(ThemeConfig(color_surface_primary="#123456"))
        widget = _ThemeHookProbe()
        widget.raise_on_theme = True
        qtbot.addWidget(widget)

        with pytest.raises(RuntimeError, match="hook failed"):
            theme.refresh_theme(widget)

        assert not theme.is_refreshing
        assert get_active_theme_manager() is None
        widget.raise_on_theme = False
        theme.refresh_theme(widget)

        assert widget.hook_count == 2
        assert "#123456" in widget.styleSheet()

    @pytest.mark.parametrize(
        "config",
        [
            ThemeConfig(font_size_base=12),
            ThemeConfig(
                font_size_base=26,
                color_interaction_selected="#004488",
                color_interaction_hover="#886600",
                color_border_default="#dddddd",
                color_text_muted="#bbbbbb",
            ),
        ],
    )
    def test_shared_styles_should_preserve_distinct_accessible_states(self, config):
        theme = Theme(config)
        app_qss = theme.app_qss()
        tooltip_qss = app_qss.split("QToolTip", maxsplit=1)[1].split("}", maxsplit=1)[0]
        list_qss = StyleList.get_list_qss(theme.config)
        checkbox_qss = StyleCheckbox.get_checkbox_style(theme.config)
        tab_qss = StyleTab.get_tabs_qss(theme.config)

        assert tooltip_qss.count("font-size:") == 1
        assert f"font-size: {theme.font_size - 2}px" in tooltip_qss
        assert theme.config.color_interaction_hover in list_qss
        assert theme.config.color_interaction_selected in list_qss
        assert "#666666" not in checkbox_qss
        assert "#AAAAAA" not in checkbox_qss
        assert theme.config.color_border_default in checkbox_qss
        assert "QTabBar::tab:disabled" in tab_qss
        assert "background: transparent;" in tab_qss
        assert "color: transparent;" in tab_qss
        assert theme.config.color_surface_disabled not in tab_qss
        assert "min-width: 30px" in list_qss
        assert "height: 14px" in list_qss

    def test_refresh_theme_should_skip_styled_subtree_when_config_unchanged(
        self, qtbot
    ):
        from PySide6.QtWidgets import QLabel

        config = ThemeConfig(color_surface_primary="#123456")
        theme = Theme(config)
        parent = _ThemeHookProbe()
        child = _ThemeHookProbe(parent)
        parent.child_probe = child
        qtbot.addWidget(parent)

        theme.refresh_theme(parent)
        assert parent.hook_count == 1
        assert child.hook_count == 1

        # Second refresh with unchanged config takes the fast path: subtrees already
        # stamped with the current generation keep their styles and hook not re-run.
        # The root itself is always re-styled (it carries the app QSS).
        theme.refresh_theme(parent)
        assert parent.hook_count == 2
        assert child.hook_count == 1
        assert "#123456" in child.styleSheet()

        # New (unstamped) widget added under the tree is still styled.
        fresh = QLabel(parent)
        theme.refresh_theme(parent)
        assert fresh.font().pixelSize() == config.font_size_base

        # Config change invalidates the fingerprint: full re-style happens.
        theme.config = ThemeConfig(color_surface_primary="#654321")
        theme.refresh_theme(parent)
        assert parent.hook_count == 4
        assert child.hook_count == 2
        assert "#654321" in child.styleSheet()

    def test_refresh_theme_should_reapply_layout_and_widget_metrics(self, qtbot):
        config = ThemeConfig()
        theme = Theme(config)
        root = QWidget()
        splitter = QSplitter(root)
        list_widget = QListWidget(splitter)
        section = _SectionThemeProbe(root)
        qtbot.addWidget(root)

        theme.refresh_theme(root)
        assert list_widget.iconSize() == QSize(20, 20)

        config.color_splitter_handle = "#123456"
        config.size_splitter_handle_width = 9
        config.size_standard_icon = 32
        config.settings_media_folder_browser_section_divider = "#654321"
        theme.refresh_theme(root)

        assert "background-color: #123456;" in splitter.styleSheet()
        assert "width: 9px;" in splitter.styleSheet()
        assert list_widget.iconSize() == QSize(32, 32)
        assert "border-bottom: 4px inset #654321;" in section.styleSheet()

    def test_icon_should_return_valid_icon_for_known_and_unknown_names(self, theme):
        from PySide6.QtGui import QIcon

        # Test valid icon
        icon = theme.icon("fa6s.folder")
        assert isinstance(icon, QIcon)
        assert not icon.isNull()

        # Test invalid icon - should not raise exception and return a valid icon
        icon_invalid = theme.icon("invalid.icon.name")
        assert isinstance(icon_invalid, QIcon)
        assert not icon_invalid.isNull()
