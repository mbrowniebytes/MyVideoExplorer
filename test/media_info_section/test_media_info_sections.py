from __future__ import annotations

from unittest.mock import MagicMock

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QTextDocument
from PySide6.QtWidgets import QPlainTextEdit

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info_section.media_info_section_actors import (
    MediaInfoActorsSection,
)
from MyVideoExplorer.media_info_section.media_info_section_common import (
    MediaInfoCommonSection,
)
from MyVideoExplorer.media_info_section.media_info_section_definitions import (
    MEDIA_INFO_CORE_SECTION_DEFINITIONS,
    MEDIA_INFO_MEDIA_SECTION_DEFINITIONS,
    MEDIA_INFO_VIEW_MODE_IMAGE_LIST,
    get_media_info_toolbar_section_definitions,
)
from MyVideoExplorer.media_info_section.media_info_section_details import (
    MediaInfoDetailsSection,
)
from MyVideoExplorer.media_info_section.media_info_section_plot import (
    PLOT_SECTION_MAXIMUM_CONTENT_HEIGHT,
    MediaInfoPlotSection,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.text.str_util import StrUtil
from MyVideoExplorer.widgets.labels.label_value_widget import LabelValueWidget
from MyVideoExplorer.widgets.simple_table.simple_table_widget import SimpleTableWidget


def test_actors_section_with_empty_then_populated_metadata_should_keep_empty_table(
    qtbot,
):
    section = MediaInfoActorsSection()
    qtbot.addWidget(section)

    section.build([])

    assert section.actors_title_widget is not None
    assert section.actors_title_widget.label_name.text() == "Actors"
    actor_table = section.actors_table_widget
    assert actor_table is not None
    assert actor_table.model.rowCount() == 0

    section.build([{"order": 1, "name": "Actor A", "role": "Hero"}])
    section.build([])

    assert actor_table.model.rowCount() == 0
    assert section.actors_title_widget.label_name.text() == "Actors"


def test_empty_detail_builds_should_create_consistent_labels_and_tables(qtbot):
    ids_section = MediaInfoDetailsSection()
    videos_section = MediaInfoDetailsSection()
    audios_section = MediaInfoDetailsSection()
    subtitles_section = MediaInfoDetailsSection()
    for section in (ids_section, videos_section, audios_section, subtitles_section):
        qtbot.addWidget(section)

    ids_section.build_ids([])
    videos_section.build_videos([])
    audios_section.build_audios([])
    subtitles_section.build_subtitles([])

    id_widget = ids_section.findChild(LabelValueWidget)
    assert id_widget is not None
    assert id_widget.label_value.text() == ""
    assert id_widget.label_value.openExternalLinks()
    for section, title in (
        (videos_section, "Videos"),
        (audios_section, "Audios"),
        (subtitles_section, "Subtitles"),
    ):
        table = section.findChild(SimpleTableWidget)
        title_widget = section.findChild(LabelValueWidget)
        assert title_widget is not None
        assert title_widget.label_name.text() == title
        assert table is not None
        assert table.model.rowCount() == 0


def test_section_rebuilds_after_nested_source_mutation(qtbot):
    section = MediaInfoActorsSection()
    qtbot.addWidget(section)
    actor_items = [{"order": 1, "name": "Actor A", "role": "Hero"}]

    section.build(actor_items)
    actor_items[0]["name"] = "Updated Actor"
    section.build(actor_items)

    actor_table = section.actors_table_widget
    assert actor_table is not None
    assert (
        actor_table.model.data(
            actor_table.model.index(0, 1), Qt.ItemDataRole.DisplayRole
        )
        == "Updated Actor"
    )


def test_id_section_rebuilds_after_nested_source_mutation(qtbot):
    section = MediaInfoDetailsSection()
    qtbot.addWidget(section)
    identifier_items = [{"type": "imdbid", "id": "tt1234567"}]

    section.build_ids(identifier_items)
    identifier_items[0]["id"] = "tt7654321"
    section.build_ids(identifier_items)

    id_widget = section.findChild(LabelValueWidget)
    assert id_widget is not None
    assert "tt7654321" in id_widget.label_value.text()


def test_stream_section_rebuilds_after_nested_source_mutation(qtbot):
    section = MediaInfoDetailsSection()
    qtbot.addWidget(section)
    video_items = [{"resolution": "1920x1080"}]

    section.build_videos(video_items)
    video_items[0]["resolution"] = "1280x720"
    section.build_videos(video_items)

    table = section.findChild(SimpleTableWidget)
    assert table is not None
    assert table.model.data(table.model.index(0, 0), Qt.ItemDataRole.DisplayRole) == (
        "1280x720"
    )


def test_stream_table_sort_should_not_mutate_parsed_metadata(qtbot):
    section = MediaInfoDetailsSection()
    qtbot.addWidget(section)
    video_items = [
        {"resolution": "1920x1080"},
        {"resolution": "1280x720"},
    ]
    original_order = [dict(video_item) for video_item in video_items]

    section.build_videos(video_items)

    assert video_items == original_order
    table = section.findChild(SimpleTableWidget)
    assert table is not None
    table.model.sort(0, Qt.SortOrder.DescendingOrder)
    assert video_items == original_order


def test_id_section_should_escape_metadata_and_open_only_valid_provider_links(qtbot):
    section = MediaInfoDetailsSection()
    qtbot.addWidget(section)
    section.build_ids(
        [
            {"type": "imdbid", "id": "tt1234567"},
            {"type": "tmdbid", "id": "12/../redirect"},
            {"type": "custom&<type>", "id": '<script>alert("x")</script>'},
            {"type": "imdbid", "id": 'tt123"><img src="https://evil.test">'},
        ]
    )

    id_widget = section.findChild(LabelValueWidget)
    assert id_widget is not None
    value_label = id_widget.label_value
    document = QTextDocument()
    document.setHtml(value_label.text())

    valid_link = document.find("imdbid: tt1234567")
    assert valid_link.charFormat().anchorHref() == (
        "https://www.imdb.com/title/tt1234567/"
    )
    assert "tmdbid: 12/../redirect" in document.toPlainText()
    assert 'custom&<type>: <script>alert("x")</script>' in document.toPlainText()
    assert 'imdbid: tt123"><img src="https://evil.test">' in document.toPlainText()
    assert document.find("tmdbid: 12/../redirect").charFormat().anchorHref() == ""
    assert "<img" not in value_label.text()
    assert value_label.openExternalLinks()


def test_common_section_should_reuse_field_widgets_for_same_view_mode(qtbot):
    str_util = MagicMock(spec=StrUtil)
    str_util.join_strings.side_effect = lambda items: ", ".join(map(str, items))
    section = MediaInfoCommonSection(str_util)
    qtbot.addWidget(section)

    section.build({"title": "First title", "year": 2024}, "media_info")
    first_title_widget = next(
        widget
        for widget in section.findChildren(LabelValueWidget)
        if widget.label_name.text() == "Title"
    )
    section.build({"title": "Updated title", "year": 2024}, "media_info")

    updated_title_widget = next(
        widget
        for widget in section.findChildren(LabelValueWidget)
        if widget.label_name.text() == "Title"
    )
    assert updated_title_widget is first_title_widget
    assert updated_title_widget.label_value.text() == "Updated title"


def test_actor_section_theme_refresh_should_reapply_child_table_theme(
    qtbot, monkeypatch
):
    section = MediaInfoActorsSection()
    qtbot.addWidget(section)
    section.build([{"order": 1, "name": "Actor A"}])
    table = section.actors_table_widget
    assert table is not None

    monkeypatch.setattr(APP_THEME, "_refreshing", True)
    section.apply_theme()

    assert section.styleSheet() == APP_THEME.bottom_border_qss()
    assert table.table.styleSheet() == APP_THEME.table_qss()
    assert table.table.horizontalHeader().font().family() == APP_THEME.font_family


def test_details_section_theme_refresh_should_reapply_child_table_theme(
    qtbot, monkeypatch
):
    section = MediaInfoDetailsSection()
    qtbot.addWidget(section)
    section.build_videos([])
    table = section.findChild(SimpleTableWidget)
    assert table is not None

    monkeypatch.setattr(APP_THEME, "_refreshing", True)
    section.apply_theme()

    assert section.styleSheet() == APP_THEME.bottom_border_qss()
    assert table.table.styleSheet() == APP_THEME.table_qss()
    assert table.table.horizontalHeader().font().family() == APP_THEME.font_family


def test_plot_section_sizing_should_account_for_width_and_explicit_lines(qtbot):
    section = MediaInfoPlotSection(lang=LangEn())
    qtbot.addWidget(section)
    assert section.plot_text_edit.maximumHeight() == 40
    section.show()
    qtbot.wait(10)
    section.plot_text_edit.setFixedWidth(120)
    long_plot = "A sentence with several words that should wrap. " * 6
    section.build(long_plot)
    qtbot.wait(10)
    narrow_height = section.plot_text_edit.maximumHeight()

    section.plot_text_edit.setFixedWidth(900)
    qtbot.wait(10)
    wide_height = section.plot_text_edit.maximumHeight()
    font_test_editor = QPlainTextEdit()
    qtbot.addWidget(font_test_editor)
    font_test_editor.setFixedWidth(900)
    font_test_editor.setPlainText(long_plot)
    font_test_editor.show()
    qtbot.wait(10)
    small_font = QFont()
    small_font.setPixelSize(8)
    font_test_editor.setFont(small_font)
    small_font_height = section._calculate_plot_text_maximum_height(
        font_test_editor, long_plot
    )
    large_font = QFont()
    large_font.setPixelSize(18)
    font_test_editor.setFont(large_font)
    large_font_height = section._calculate_plot_text_maximum_height(
        font_test_editor, long_plot
    )
    many_lines = "\n".join("A short line" for _ in range(30))
    multiline_height = section._calculate_plot_text_maximum_height(
        section.plot_text_edit, many_lines
    )

    assert narrow_height > wide_height
    assert large_font_height > small_font_height
    assert multiline_height == PLOT_SECTION_MAXIMUM_CONTENT_HEIGHT
    assert section._calculate_plot_text_maximum_height(section.plot_text_edit, "") == 40
    assert (
        section.plot_text_edit.lineWrapMode()
        == section.plot_text_edit.LineWrapMode.WidgetWidth
    )


def test_toolbar_section_definitions_should_match_each_view_mode():
    assert get_media_info_toolbar_section_definitions("media_info") == [
        *MEDIA_INFO_CORE_SECTION_DEFINITIONS,
        *MEDIA_INFO_MEDIA_SECTION_DEFINITIONS,
        ("section_actors", "Actors"),
    ]
    image_list_definitions = get_media_info_toolbar_section_definitions(
        MEDIA_INFO_VIEW_MODE_IMAGE_LIST
    )
    assert image_list_definitions == [
        *MEDIA_INFO_CORE_SECTION_DEFINITIONS,
        ("section_actors", "Actors"),
    ]
