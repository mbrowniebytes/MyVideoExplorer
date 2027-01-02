from __future__ import annotations

from threading import Event, Timer
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QLineEdit, QToolButton

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.settings.settings_tags import SettingsTagsTab
from MyVideoExplorer.settings.tag_item import TagItem
from MyVideoExplorer.settings.tags_export_payload import TagsExportPayload
from MyVideoExplorer.tag_cloud.tag_cloud_settings import TagCloudSettings
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton


def _monkeypatch_cfg_paths(monkeypatch, tmp_path):
    """Point all settings_state config paths at tmp_path."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    for name in (
        "SETTINGS_STATE_FILE",
        "SETTINGS_APP_FILE",
        "SETTINGS_PLAYER_FILE",
        "SETTINGS_UI_FILE",
        "SETTINGS_MEDIA_FILE",
        "SETTINGS_FILTER_FILE",
    ):
        monkeypatch.setattr(
            f"MyVideoExplorer.settings.settings_state.{name}",
            cfg_dir / f"{name.removeprefix('SETTINGS_').lower()}.json",
        )
    for name in (
        "DEFAULTS_STATE_FILE",
        "DEFAULTS_APP_FILE",
        "DEFAULTS_PLAYER_FILE",
        "DEFAULTS_UI_FILE",
        "DEFAULTS_MEDIA_FILE",
        "DEFAULTS_FILTER_FILE",
    ):
        monkeypatch.setattr(
            f"MyVideoExplorer.settings.settings_state.{name}",
            cfg_dir / "defaults" / f"{name.removeprefix('DEFAULTS_').lower()}.json",
        )
    monkeypatch.setattr("MyVideoExplorer.settings.settings_state.CFG_DIR", cfg_dir)
    monkeypatch.setattr(
        "MyVideoExplorer.settings.settings_state.PACKAGE_CFG_DIR",
        cfg_dir / "defaults",
    )


def _make_state_and_store(tmp_path):
    state = SettingsState(MagicMock(), filter_db_path=tmp_path / "filter_catalog.db")
    store = DbTags(state, tmp_path / "tag_catalog.db")
    return state, store


def _wait_for_tag_catalog(qtbot, widget):
    controller = widget._catalog_controller
    assert controller is not None
    qtbot.waitUntil(
        lambda: controller._active_worker is None and not controller._pending_requests,
        timeout=1000,
    )


def test_settings_tag_cloud_should_use_injected_language(qtbot):
    lang = LangEn()
    lang.ui.tag_cloud.sort_label = "Label order"
    state = MagicMock()
    state.tags = []
    state.tags_changed = MagicMock()
    state.tag_counts_changed = MagicMock()

    widget = SettingsTagsTab(state, MagicMock(), lang)
    qtbot.addWidget(widget)

    assert widget.tag_cloud_settings.lang is lang
    assert widget.tag_cloud_settings.cloud.lang is lang
    assert any(
        label.text() == "Label order"
        for label in widget.tag_cloud_settings.cloud.findChildren(QLabel)
    )


def test_tag_settings_edits_and_deletes_are_saved_immediately(
    qtbot, tmp_path, monkeypatch
):
    _monkeypatch_cfg_paths(monkeypatch, tmp_path)
    state, store = _make_state_and_store(tmp_path)
    store.replace_catalog(
        [
            {"tag": "Favorite", "color": "#ff0000"},
            {"tag": "Comedy", "color": "#00ff00"},
        ],
        {},
        [],
    )
    widget = TagCloudSettings(state, store)
    qtbot.addWidget(widget)
    _wait_for_tag_catalog(qtbot, widget)
    cloud_set_tags = MagicMock(wraps=widget.cloud.set_tags)
    monkeypatch.setattr(widget.cloud, "set_tags", cloud_set_tags)
    state.tag_counts_changed.emit()
    qtbot.waitUntil(lambda: cloud_set_tags.call_count == 1, timeout=1000)
    cloud_set_tags.assert_called_once()

    initial_chip = next(
        chip for tag, chip in widget.cloud._tag_widgets if tag["tag"] == "Favorite"
    )
    initial_label = initial_chip.findChild(QToolButton)
    assert initial_label is not None
    assert "background-color: #ff0000" in initial_label.styleSheet()
    assert "padding: 3px 5px;" in initial_label.styleSheet()
    initial_style = initial_label.styleSheet()
    APP_THEME.apply_standard_widget_styles(initial_label)
    assert initial_label.styleSheet() == initial_style
    color_icon = initial_chip.findChild(QToolButton, "edit_tag_color")
    search_icon = initial_chip.findChild(QToolButton, "search_tag")
    initial_layout = initial_chip.layout()
    assert color_icon is not None and search_icon is not None
    assert initial_layout is not None
    assert initial_layout.indexOf(color_icon) < initial_layout.indexOf(search_icon)

    favorite_chip = next(
        chip for tag, chip in widget.cloud._tag_widgets if tag["tag"] == "Favorite"
    )
    favorite_button = favorite_chip.findChild(QToolButton)
    assert favorite_button is not None
    qtbot.mouseDClick(favorite_button, Qt.MouseButton.LeftButton)
    name_edit = favorite_chip.findChild(QLineEdit)
    assert name_edit is not None
    name_edit.setText("MustWatch")
    monkeypatch.setattr(
        "MyVideoExplorer.tag_cloud.tag_cloud_widget.QColorDialog.getColor",
        lambda *_args: QColor("#112233"),
    )
    color_button = favorite_chip.findChild(QToolButton, "edit_tag_color_inline")
    save_button = favorite_chip.findChild(QToolButton, "save_tag_edit")
    assert color_button is not None and save_button is not None
    color_button.click()
    save_button.click()
    expected_tags = [
        {"tag": "Comedy", "color": "#00ff00"},
        {"tag": "MustWatch", "color": "#112233"},
    ]
    qtbot.waitUntil(
        lambda: (
            store.list_tags() == expected_tags
            and state.tags == expected_tags
            and [tag["tag"] for tag in widget.cloud.tags] == ["Comedy", "MustWatch"]
        ),
        timeout=1000,
    )
    assert store.list_tags() == expected_tags
    assert state.tags == expected_tags

    comedy_chip = next(
        chip for tag, chip in widget.cloud._tag_widgets if tag["tag"] == "Comedy"
    )
    delete_button = next(
        button
        for button in comedy_chip.findChildren(DelayedDeleteButton)
        if button.toolTip().startswith("Delete Comedy")
    )
    assert not delete_button.icon().isNull()
    assert delete_button.iconSize().width() == 14
    assert delete_button.property("preserve_custom_style")
    assert "border: none" in delete_button.styleSheet()
    widget.show()
    delete_button._unlock()
    delete_button.click()

    expected_tags = [{"tag": "MustWatch", "color": "#112233"}]
    qtbot.waitUntil(
        lambda: (
            store.list_tags() == expected_tags
            and state.tags == expected_tags
            and [tag["tag"] for tag in widget.cloud.tags] == ["MustWatch"]
        ),
        timeout=1000,
    )
    assert store.list_tags() == expected_tags
    assert state.tags == expected_tags

    store.add_catalog_tag("CreatedFromMedia")
    qtbot.waitUntil(
        lambda: any(tag["tag"] == "CreatedFromMedia" for tag in widget.cloud.tags),
        timeout=1000,
    )
    assert any(tag["tag"] == "CreatedFromMedia" for tag in widget.cloud.tags)


def test_tag_cloud_filter_and_sort(qtbot):
    from MyVideoExplorer.tag_cloud.tag_cloud_widget import TagCloudWidget

    cloud = TagCloudWidget(
        [
            {"tag": "Comedy", "color": "#00ff00", "qty": 2},
            {"tag": "Favorite", "color": "#ff0000", "qty": 9},
            {"tag": "Drama", "color": "#0000ff", "qty": 4},
        ],
        editable=True,
        selectable=True,
    )
    qtbot.addWidget(cloud)

    cloud.sort_combo.setCurrentIndex(
        cloud.sort_combo.findData(TagCloudWidget.SORT_QUANTITY)
    )
    assert cloud.sort_combo.currentText() == "0-9"
    assert [cloud.sort_combo.itemText(i) for i in range(2)] == ["A-Z", "0-9"]
    assert [tag["tag"] for tag, _chip in cloud._tag_widgets] == [
        "Favorite",
        "Drama",
        "Comedy",
    ]
    font_sizes = {}
    for tag, chip in cloud._tag_widgets:
        tag_button = chip.findChild(QToolButton)
        assert tag_button is not None
        font_sizes[tag["tag"]] = tag_button.font().pointSize()
    assert font_sizes["Favorite"] > font_sizes["Comedy"]
    cloud.filter_edit.setText("dra")
    assert [tag["tag"] for tag, _chip in cloud._tag_widgets] == ["Drama"]

    selected = []
    cloud.tag_selected.connect(
        lambda name, is_selected: selected.append((name, is_selected))
    )
    chip = cloud._tag_widgets[0][1]
    tag_button = chip.findChild(QToolButton)
    assert tag_button is not None
    tag_button.click()
    assert selected == [("Drama", True)]
    assert cloud.selected_tags == ["Drama"]


@pytest.mark.parametrize("raises", [False, True])
def test_rejected_catalog_edit_should_keep_input_and_allow_retry(qtbot, raises):
    state = MagicMock()
    state.tags = [{"tag": "Favorite", "color": "#ff0000"}]
    state.tags_changed = MagicMock()
    state.tag_counts_changed = MagicMock()
    store = MagicMock()
    renamed_tags = [{"tag": "Renamed", "color": "#ff0000"}]
    store.list_tags.side_effect = [state.tags, state.tags, renamed_tags]
    store.get_tag_counts.return_value = {}
    store.update_catalog_tag.side_effect = (
        [RuntimeError("write failed"), True] if raises else [False, True]
    )
    widget = TagCloudSettings(state, store)
    qtbot.addWidget(widget)
    _wait_for_tag_catalog(qtbot, widget)

    tag, chip = widget.cloud._tag_widgets[0]
    widget.cloud._edit_chip(chip, tag)
    name_edit = chip.findChild(QLineEdit, "edit_tag_name")
    save_button = chip.findChild(QToolButton, "save_tag_edit")
    assert name_edit is not None and save_button is not None
    name_edit.setText("Renamed")
    expected_error = (
        "write failed" if raises else widget.lang.ui.tag_cloud.tag_change_save_error
    )
    save_button.click()

    qtbot.waitUntil(
        lambda: widget.cloud.operation_status_label.text() == expected_error,
        timeout=1000,
    )
    retained_edit = next(
        (
            edit
            for _tag, current_chip in widget.cloud._tag_widgets
            if (edit := current_chip.findChild(QLineEdit, "edit_tag_name"))
        ),
        None,
    )
    assert retained_edit is not None and retained_edit.text() == "Renamed"
    assert widget.cloud.operation_status_label.text() == expected_error
    assert widget.cloud._tags == [{"tag": "Favorite", "color": "#ff0000", "qty": 0}]

    retained_chip = next(
        chip
        for _tag, chip in widget.cloud._tag_widgets
        if chip.findChild(QLineEdit, "edit_tag_name") is retained_edit
    )
    retry_button = retained_chip.findChild(QToolButton, "save_tag_edit")
    assert retry_button is not None
    assert widget.cloud.isEnabled()
    assert retained_edit.isEnabled()
    assert retry_button.isEnabled()
    retry_button.click()

    qtbot.waitUntil(lambda: store.update_catalog_tag.call_count == 2, timeout=1000)
    qtbot.waitUntil(
        lambda: [tag["tag"] for tag in widget.cloud.tags] == ["Renamed"],
        timeout=1000,
    )
    assert [tag["tag"] for tag in widget.cloud.tags] == ["Renamed"]
    assert widget.cloud.operation_status_label.isHidden()


def test_rejected_catalog_delete_should_keep_tag_and_show_error(qtbot):
    state = MagicMock()
    state.tags = [{"tag": "Favorite", "color": "#ff0000"}]
    state.tags_changed = MagicMock()
    state.tag_counts_changed = MagicMock()
    store = MagicMock()
    store.list_tags.return_value = state.tags
    store.get_tag_counts.return_value = {"favorite": 1}
    store.delete_catalog_tag.return_value = False
    widget = TagCloudSettings(state, store)
    qtbot.addWidget(widget)
    _wait_for_tag_catalog(qtbot, widget)

    delete_button = widget.cloud._tag_widgets[0][1].findChild(DelayedDeleteButton)
    assert delete_button is not None
    widget.cloud._delete_tag("Favorite")

    qtbot.waitUntil(
        lambda: (
            widget.cloud.operation_status_label.text()
            == widget.lang.ui.tag_cloud.tag_change_save_error
        ),
        timeout=1000,
    )
    assert [tag["tag"] for tag in widget.cloud.tags] == ["Favorite"]
    assert (
        widget.cloud.operation_status_label.text()
        == widget.lang.ui.tag_cloud.tag_change_save_error
    )


def test_count_refresh_should_reuse_catalog_snapshot(qtbot):
    state = MagicMock()
    state.tags = [{"tag": "Favorite", "color": "#ff0000"}]
    state.tags_changed = MagicMock()
    state.tag_counts_changed = MagicMock()
    store = MagicMock()
    store.list_tags.return_value = state.tags
    store.get_tag_counts.return_value = {"favorite": 2}
    widget = TagCloudSettings(state, store)
    qtbot.addWidget(widget)
    _wait_for_tag_catalog(qtbot, widget)
    store.list_tags.reset_mock()
    store.get_tag_counts.reset_mock()

    widget._on_tag_counts_changed()

    qtbot.waitUntil(lambda: store.get_tag_counts.called, timeout=1000)
    store.list_tags.assert_not_called()
    store.get_tag_counts.assert_called_once_with()


def test_rejected_catalog_add_should_keep_new_tag_input(qtbot):
    state = MagicMock()
    state.tags = []
    state.tags_changed = MagicMock()
    state.tag_counts_changed = MagicMock()
    store = MagicMock()
    store.list_tags.return_value = []
    store.get_tag_counts.return_value = {}
    store.add_catalog_tag.return_value = False
    widget = TagCloudSettings(state, store)
    qtbot.addWidget(widget)
    _wait_for_tag_catalog(qtbot, widget)
    widget.cloud._begin_add_tag()
    chip = widget.cloud._tag_widgets[0][1]
    name_edit = chip.findChild(QLineEdit, "edit_tag_name")
    save_button = chip.findChild(QToolButton, "save_tag_edit")
    assert name_edit is not None and save_button is not None
    name_edit.setText("New tag")

    save_button.click()

    qtbot.waitUntil(
        lambda: (
            widget.cloud.operation_status_label.text()
            == widget.lang.ui.tag_cloud.tag_change_save_error
        ),
        timeout=1000,
    )
    assert name_edit.text() == "New tag"
    assert not widget.cloud.operation_status_label.isHidden()


def test_rejected_catalog_color_change_should_keep_authoritative_color(
    qtbot, monkeypatch
):
    state = MagicMock()
    state.tags = [{"tag": "Favorite", "color": "#ff0000"}]
    state.tags_changed = MagicMock()
    state.tag_counts_changed = MagicMock()
    store = MagicMock()
    store.list_tags.return_value = state.tags
    store.get_tag_counts.return_value = {}
    store.set_tag_color.return_value = False
    widget = TagCloudSettings(state, store)
    qtbot.addWidget(widget)
    _wait_for_tag_catalog(qtbot, widget)
    monkeypatch.setattr(
        "MyVideoExplorer.tag_cloud.tag_cloud_widget.QColorDialog.getColor",
        lambda *_args: QColor("#112233"),
    )
    color_button = widget.cloud._tag_widgets[0][1].findChild(
        QToolButton, "edit_tag_color"
    )
    assert color_button is not None

    color_button.click()

    qtbot.waitUntil(
        lambda: (
            widget.cloud.operation_status_label.text()
            == widget.lang.ui.tag_cloud.tag_change_save_error
        ),
        timeout=1000,
    )
    assert widget.cloud._tags[0]["color"] == "#ff0000"
    assert not widget.cloud.operation_status_label.isHidden()


def test_tag_cloud_confirms_only_tags_with_counts_at_least_ten(qtbot):
    from MyVideoExplorer.tag_cloud.tag_cloud_widget import TagCloudWidget

    cloud = TagCloudWidget(
        [
            {"tag": "Small", "qty": 9},
            {"tag": "Large", "qty": 10},
        ],
        deletable=True,
        confirm_delete_at_count=10,
    )
    qtbot.addWidget(cloud)

    buttons = {
        tag["tag"]: chip.findChild(DelayedDeleteButton)
        for tag, chip in cloud._tag_widgets
    }
    assert buttons["Small"] is not None
    assert buttons["Small"].confirmation_message is None
    assert buttons["Large"] is not None
    confirmation_message = buttons["Large"].confirmation_message
    assert confirmation_message is not None
    assert "used by 10 media items" in confirmation_message


def test_settings_tags_can_create_tag(qtbot, tmp_path, monkeypatch):
    _monkeypatch_cfg_paths(monkeypatch, tmp_path)
    state, store = _make_state_and_store(tmp_path)
    settings_tab = SettingsTagsTab(state, MagicMock(), LangEn(), tag_store=store)
    qtbot.addWidget(settings_tab)
    settings_tab.show()
    _wait_for_tag_catalog(qtbot, settings_tab.tag_cloud_settings)
    qtbot.wait(10)

    cloud = settings_tab.tag_cloud_settings.cloud
    add_button = cloud.findChild(QToolButton, "add_tag_button")
    assert add_button is not None and not add_button.icon().isNull()
    cloud_layout = cloud.layout()
    assert cloud_layout is not None
    controls_item = cloud_layout.itemAt(0)
    assert controls_item is not None
    controls = controls_item.layout()
    assert controls is not None
    assert controls.indexOf(add_button) == controls.indexOf(cloud.sort_combo) + 1
    add_button.click()

    draft_chip = cloud._tag_widgets[-1][1]
    name_edit = draft_chip.findChild(QLineEdit, "edit_tag_name")
    save_button = draft_chip.findChild(QToolButton, "save_tag_edit")
    assert name_edit is not None and save_button is not None
    # Focus may not be set immediately in headless Qt; force it for the test
    name_edit.setFocus()
    assert not save_button.isEnabled()
    name_edit.setText("NewTag")
    assert save_button.isEnabled()
    save_button.click()

    expected_tags = [{"tag": "NewTag", "color": "#808080"}]
    qtbot.waitUntil(
        lambda: (
            store.list_tags() == expected_tags
            and state.tags == expected_tags
            and [tag["tag"] for tag in settings_tab.tag_cloud_settings.cloud.tags]
            == ["NewTag"]
        ),
        timeout=1000,
    )
    assert store.list_tags() == expected_tags
    assert settings_tab.save_btn is None
    assert settings_tab.reset_btn is None
    assert any(
        tag["tag"] == "NewTag" for tag in settings_tab.tag_cloud_settings.cloud.tags
    )


def test_tag_import_rejected_write_should_report_failure(qtbot):
    store = MagicMock()
    store.list_tags.return_value = []
    store.get_tag_counts.return_value = {}
    store.add_catalog_tag.return_value = False
    tab = SettingsTagsTab(MagicMock(), MagicMock(), LangEn(), tag_store=store)
    qtbot.addWidget(tab)
    _wait_for_tag_catalog(qtbot, tab.tag_cloud_settings)

    with (
        patch("MyVideoExplorer.settings.settings_tags.QMessageBox.critical") as error,
        patch(
            "MyVideoExplorer.settings.settings_tags.QMessageBox.information"
        ) as success,
    ):
        tab._on_import_data_ready(
            TagsExportPayload(app_version="1.0", tags=[TagItem(tag="Rejected")])
        )
        tab._on_import_finished()
        qtbot.waitUntil(lambda: error.called, timeout=5000)

    store.add_catalog_tag.assert_called_once_with(
        "Rejected", "#808080", publish_state=False
    )
    error.assert_called_once()
    assert "Rejected" in error.call_args.args[2]
    success.assert_not_called()


def test_tag_import_should_update_existing_colors_and_add_new_tags(
    qtbot, tmp_path, monkeypatch
):
    _monkeypatch_cfg_paths(monkeypatch, tmp_path)
    state, store = _make_state_and_store(tmp_path)
    store.replace_catalog([{"tag": "Existing", "color": "#000000"}], {}, [])
    tab = SettingsTagsTab(state, MagicMock(), LangEn(), tag_store=store)
    qtbot.addWidget(tab)
    _wait_for_tag_catalog(qtbot, tab.tag_cloud_settings)
    expected_tags = [
        {"tag": "Existing", "color": "#ff0000"},
        {"tag": "New", "color": "#00ff00"},
    ]

    with patch(
        "MyVideoExplorer.settings.settings_tags.QMessageBox.information"
    ) as success:
        tab._on_import_data_ready(
            TagsExportPayload(
                app_version="1.0",
                tags=[
                    TagItem(tag="Existing", color="#ff0000"),
                    TagItem(tag="New", color="#00ff00"),
                ],
            )
        )
        tab._on_import_finished()
        qtbot.waitUntil(lambda: success.called, timeout=5000)

    qtbot.waitUntil(
        lambda: store.list_tags() == expected_tags and state.tags == expected_tags,
        timeout=2000,
    )
    assert store.list_tags() == expected_tags


def test_tag_import_persistence_should_not_block_the_gui(qtbot):
    state = MagicMock()
    store = MagicMock()
    store.list_tags.return_value = []
    write_started = Event()
    release_write = Event()
    ui_heartbeat = Event()

    def delayed_write(*_args, **_kwargs):
        write_started.set()
        release_write.wait(2)
        return True

    store.add_catalog_tag.side_effect = delayed_write
    tab = SettingsTagsTab(state, MagicMock(), LangEn(), tag_store=store)
    qtbot.addWidget(tab)
    _wait_for_tag_catalog(qtbot, tab.tag_cloud_settings)
    release_timer = Timer(0.2, release_write.set)
    release_timer.start()
    QTimer.singleShot(0, ui_heartbeat.set)

    with (
        patch(
            "MyVideoExplorer.settings.settings_tags.QMessageBox.information"
        ) as success,
        patch("MyVideoExplorer.settings.settings_tags.QMessageBox.critical") as error,
    ):
        try:
            tab._on_import_data_ready(
                TagsExportPayload(
                    app_version="1.0",
                    tags=[TagItem(tag=f"Delayed Import {index}") for index in range(5)],
                )
            )
            assert not release_write.is_set()
            assert write_started.wait(1)
            qtbot.waitUntil(ui_heartbeat.is_set, timeout=1000)
            tab._on_import_finished()
            assert not success.called
        finally:
            release_write.set()
            release_timer.cancel()

        qtbot.waitUntil(lambda: success.called or error.called, timeout=2000)

    assert store.add_catalog_tag.call_count == 5
    assert all(
        call.kwargs["publish_state"] is False
        for call in store.add_catalog_tag.call_args_list
    )
    success.assert_called_once()
    error.assert_not_called()


def test_tag_name_validation(qtbot, tmp_path, monkeypatch):
    """Wiring check: the tag editor enforces shared name validation.
    The validation matrix itself lives in test_tag_util.py and in
    test_tag_name_validation_should_match_shared_pattern below."""
    _monkeypatch_cfg_paths(monkeypatch, tmp_path)
    state, store = _make_state_and_store(tmp_path)
    settings_tab = SettingsTagsTab(state, MagicMock(), LangEn(), tag_store=store)
    qtbot.addWidget(settings_tab)
    _wait_for_tag_catalog(qtbot, settings_tab.tag_cloud_settings)
    cloud = settings_tab.tag_cloud_settings.cloud
    add_button = cloud.findChild(QToolButton, "add_tag_button")
    assert add_button is not None

    def add_draft(name):
        add_button.click()
        draft_chip = cloud._tag_widgets[-1][1]
        name_edit = draft_chip.findChild(QLineEdit, "edit_tag_name")
        save_button = draft_chip.findChild(QToolButton, "save_tag_edit")
        assert name_edit is not None and save_button is not None
        name_edit.setText(name)
        save_button.click()

    # Valid name is stored; invalid name (slashes/quotes) is rejected.
    add_draft("Action")
    qtbot.waitUntil(
        lambda: (
            [tag["tag"] for tag in store.list_tags()] == ["Action"]
            and [tag["tag"] for tag in state.tags] == ["Action"]
            and [tag["tag"] for tag in settings_tab.tag_cloud_settings.cloud.tags]
            == ["Action"]
        ),
        timeout=1000,
    )
    qtbot.waitUntil(
        lambda: [tag["tag"] for tag in store.list_tags()] == ["Action"],
        timeout=1000,
    )
    assert [tag["tag"] for tag in store.list_tags()] == ["Action"]

    add_draft("Sci/Fi")
    assert [tag["tag"] for tag in store.list_tags()] == ["Action"]


@pytest.mark.parametrize(
    ("tag_name", "is_valid"),
    [
        ("ValidTag", True),
        ("Action123", True),
        ("Has Space", True),
        ("Has-Dash", True),
        ("Has_Underscore", True),
        ("Has.Dot", True),
        ("123", True),
        ("Sci/Fi", False),
        ("Tag's", False),
        ("", False),
    ],
)
def test_tag_name_validation_should_match_shared_pattern(tag_name, is_valid):
    """normalize_tags and is_valid_tag_name share the same validation."""
    assert SettingsState.is_valid_tag_name(tag_name) is is_valid
    result = SettingsState.normalize_tags([{"tag": tag_name, "color": "#ff0000"}])
    assert [item["tag"] for item in result] == ([tag_name] if is_valid else [])
