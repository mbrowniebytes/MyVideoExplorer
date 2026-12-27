from __future__ import annotations

from unittest.mock import MagicMock

from PySide6.QtCore import QObject, Signal
from PySide6.QtTest import QSignalSpy

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.tag_cloud.tag_button import TagButton
from MyVideoExplorer.tag_cloud.tag_cloud_media import TagCloudMedia
from MyVideoExplorer.tag_cloud.tag_cloud_widget import (
    TagCloudWidget,
    set_tag_cloud_sort_mode,
)


class _TagState(QObject):
    tags_changed = Signal()
    tag_counts_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[dict[str, str]] = []

    def add_tag(self, tag: str) -> bool:
        self.tags.append({"tag": tag, "color": "#808080"})
        self.tags_changed.emit()
        return True

    def set_tags(self, tags: list[dict[str, str]]) -> None:
        self.tags = tags
        self.tags_changed.emit()


def _layout_tag_names(layout) -> list[str]:
    names = []
    for index in range(layout.count()):
        row = layout.itemAt(index).widget()
        if row is not None:
            label = row.findChild(TagButton)
            if label is not None:
                names.append(label.text())
    return names


def test_media_sort_and_count_updates_should_refresh_all_views(qtbot):
    set_tag_cloud_sort_mode(TagCloudWidget.SORT_NAME)
    state = _TagState()
    counts = {"zulu": 20, "alpha": 2}
    store = MagicMock()
    store.list_tags.return_value = [
        {"tag": "Zulu", "color": "#ff0000"},
        {"tag": "Alpha", "color": "#00ff00"},
    ]
    store.get_tag_counts.side_effect = lambda: dict(counts)
    media = TagCloudMedia(state, store)
    qtbot.addWidget(media)
    media.set_tags(["Zulu", "Alpha"])
    media.set_enabled(True)
    media.show()
    qtbot.waitUntil(lambda: media._tag_counts == counts, timeout=1000)
    media._show_tag_cloud()
    popup = media._popup
    assert popup is not None

    try:
        media.sort_combo.setCurrentIndex(
            media.sort_combo.findData(TagCloudWidget.SORT_QUANTITY)
        )
        assert popup.cloud.sort_combo.currentData() == TagCloudWidget.SORT_QUANTITY
        assert _layout_tag_names(media.tags_layout) == ["Zulu", "Alpha"]

        counts.update({"zulu": 1, "alpha": 20})
        state.tag_counts_changed.emit()

        qtbot.waitUntil(
            lambda: _layout_tag_names(media.tags_layout) == ["Alpha", "Zulu"]
        )
        assert _layout_tag_names(popup.assigned_layout) == [
            "Alpha (20)",
            "Zulu (1)",
        ]
    finally:
        set_tag_cloud_sort_mode(TagCloudWidget.SORT_NAME)


def test_rejected_catalog_changes_should_keep_authoritative_media_tags(qtbot):
    state = _TagState()
    store = MagicMock()
    store.list_tags.return_value = [{"tag": "Favorite", "color": "#ff0000"}]
    store.get_tag_counts.return_value = {"favorite": 1}
    store.set_tag_color.return_value = False
    store.update_catalog_tag.return_value = False
    media = TagCloudMedia(state, store)
    qtbot.addWidget(media)
    media.set_tags(["Favorite"])
    media.set_enabled(True)
    media.show()
    qtbot.waitUntil(lambda: media._tag_colors == {"favorite": "#ff0000"}, timeout=1000)
    media._show_tag_cloud()
    popup = media._popup
    assert popup is not None
    media.tag_removed.connect(lambda _tag: None)

    popup.tag_color_changed.emit("Favorite", "#00ff00")
    qtbot.waitUntil(lambda: popup.operation_status_label.isVisible(), timeout=1000)
    assert popup.operation_status_label.isVisible()
    assert media._tag_colors["favorite"] == "#ff0000"

    popup.tag_edited.emit("Favorite", {"tag": "Renamed", "color": "#ff0000"})
    qtbot.waitUntil(lambda: popup.operation_status_label.isVisible(), timeout=1000)
    assert popup.operation_status_label.isVisible()
    assert media.tags == ["Favorite"]

    popup.tag_removed.emit("Favorite")
    assert popup.operation_status_label.isVisible()
    assert media.tags == ["Favorite"]


def test_committed_tag_creation_should_assign_when_snapshot_reload_fails(qtbot):
    state = _TagState()
    store = MagicMock()
    store.list_tags.return_value = []
    store.get_tag_counts.return_value = {}
    store.add_catalog_tag.return_value = True
    media = TagCloudMedia(state, store)
    qtbot.addWidget(media)
    controller = media._catalog_controller
    assert controller is not None
    qtbot.waitUntil(lambda: controller._active_worker is None, timeout=1000)
    store.list_tags.side_effect = RuntimeError("snapshot unavailable")
    added = QSignalSpy(media.tag_added)

    media._create_and_add_tag("NewTag")

    qtbot.waitUntil(lambda: added.count() == 1, timeout=1000)
    store.add_catalog_tag.assert_called_once_with(
        "NewTag", "#808080", publish_state=False
    )
    assert added.count() == 1


def test_media_tag_cloud_uses_injected_language_for_copy(qtbot):
    lang = LangEn()
    strings = lang.ui.tag_cloud
    strings.media_tags_title = "Assigned labels"
    strings.add_tag_accessible_name = "Attach label"
    strings.sort_by_name = "Label name"
    strings.sort_by_quantity = "Label count"
    strings.sort_tags_tooltip = "Order labels"
    strings.tag_colors_database_required = "A tag database is needed for colors"

    media = TagCloudMedia(lang=lang)
    qtbot.addWidget(media)

    assert media.lang is lang
    assert media.title_label.text() == "Assigned labels"
    assert media.add_button.accessibleName() == "Attach label"
    assert media.sort_combo.itemText(0) == "Label name"
    assert media.sort_combo.itemText(1) == "Label count"
    assert media.sort_combo.toolTip() == "Order labels"
    assert media.sort_combo.itemData(0) == TagCloudWidget.SORT_NAME
    assert media.sort_combo.itemData(1) == TagCloudWidget.SORT_QUANTITY

    media._build_popup()
    assert media._popup is not None
    assert media._popup.lang is lang
    assert media._popup.cloud.lang is lang

    media._change_catalog_tag_color("Action", "#00ff00")
    assert media._popup.operation_status_label.text() == (
        "A tag database is needed for colors"
    )
