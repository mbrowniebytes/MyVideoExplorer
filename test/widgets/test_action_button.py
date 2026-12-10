from __future__ import annotations

from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton


def test_action_button_sets_icon_tooltip_and_background_matched_border(qtbot):
    button = ActionButton(
        icon_name="fa6s.magnifying-glass",
        tooltip="Search",
    )
    qtbot.addWidget(button)

    style = button.styleSheet()
    surface = APP_THEME.config.color_surface_primary
    assert not button.icon().isNull()
    assert button.toolTip() == "Search"
    assert f"border: 1px solid {surface};" in style
    APP_THEME.setup_button(button)
    assert f"border: 1px solid {surface};" in button.styleSheet()


def test_delayed_delete_button_is_an_action_button(qtbot):
    button = DelayedDeleteButton(unlock_delay_ms=0)
    qtbot.addWidget(button)

    assert isinstance(button, ActionButton)


def test_action_button_should_track_dynamic_accessible_name_sources(qtbot):
    button = ActionButton(icon_name="fa6s.folder-open")
    qtbot.addWidget(button)

    button.setToolTip("Select folder")
    assert button.accessibleName() == "Select folder"

    button.setText("Browse")
    assert button.accessibleName() == "Browse"

    button.setToolTip("Choose a folder")
    assert button.accessibleName() == "Browse"


def test_action_button_should_preserve_explicit_accessible_name(qtbot):
    button = ActionButton(
        icon_name="fa6s.folder-open",
        tooltip="Select folder",
        accessible_name="Open media folder",
    )
    qtbot.addWidget(button)

    button.setToolTip("Choose another folder")
    button.setText("Browse")

    assert button.accessibleName() == "Open media folder"
