from __future__ import annotations

from copy import deepcopy
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QLabel

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info_view import MediaInfoView
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil


class TestMediaInfoView:
    @pytest.fixture
    def mock_nfo_data(self):
        return {
            "title": "Test Movie",
            "year": 2024,
            "plot": "A test plot for a test movie.",
            "genres": ["Action", "Sci-Fi"],
            "actors": [
                {"name": "Actor A", "role": "Hero"},
                {"name": "Actor B", "role": "Villain"},
            ],
            "director": "Director X",
            "rating": 8.5,
            "votes": 100,
            "runtime": 120,
            "ids": [{"site": "imdb", "id": "tt1234567"}],
            "videos": [
                {"width": 1920, "height": 1080, "codec": "h264", "aspect": "1.78"}
            ],
            "audios": [{"codec": "ac3", "channels": 6, "language": "eng"}],
            "subtitles": [{"language": "eng"}],
        }

    @pytest.fixture
    def media_info_view(self, qtbot):
        nfo_parse_util = MagicMock(spec=NfoParseUtil)
        str_util = MagicMock(spec=StrUtil)
        log_util = MagicMock(spec=LogUtil)
        # Mock StrUtil methods
        str_util.join_strings.side_effect = lambda items: ", ".join(map(str, items))

        view = MediaInfoView(nfo_parse_util, str_util, log_util, LangEn())
        qtbot.addWidget(view)
        return view

    def test_initial_empty_metadata_should_show_one_placeholder(self, media_info_view):
        assert media_info_view.view_mode == "media_info"
        empty_labels = [
            label
            for label in media_info_view.findChildren(QLabel)
            if label.text() == media_info_view.lang.ui.media_info.empty_nfo
        ]

        assert len(empty_labels) == 1
        assert media_info_view.scroll_content_widget.section_widgets_by_id == {}
        assert all(
            button.isChecked()
            for button in media_info_view.toolbar_widget.section_toggle_buttons_by_id.values()
        )

    def test_empty_placeholder_should_use_injected_language_text(self, media_info_view):
        empty_nfo_text = "Localized empty NFO"
        media_info_view.lang.ui.media_info.empty_nfo = empty_nfo_text

        media_info_view.clear_nfo()

        placeholder = media_info_view.scroll_content_widget.section_layout.itemAt(
            0
        ).widget()
        assert placeholder.text() == empty_nfo_text

    def test_section_build_timer_is_owned_by_view(self, media_info_view):
        assert media_info_view._section_build_timer.parent() is media_info_view
        assert media_info_view._section_build_timer.isSingleShot()

    def test_refresh_calls_nfo_parse(self, media_info_view, mock_nfo_data):
        media_info_view.nfo_parse_util.parse_nfo.return_value = mock_nfo_data

        with patch.object(media_info_view, "set_movie_info") as mock_set:
            media_info_view.refresh("/some/path")
            media_info_view.nfo_parse_util.parse_nfo.assert_called_with(
                folder_path="/some/path"
            )
            mock_set.assert_called_with(mock_nfo_data)

    @pytest.mark.parametrize("parsed_movie_info", [None, {}])
    def test_refresh_with_missing_or_invalid_nfo_should_show_empty_state(
        self, media_info_view, mock_nfo_data, parsed_movie_info
    ):
        media_info_view.set_movie_info(mock_nfo_data)
        media_info_view.nfo_parse_util.parse_nfo.return_value = parsed_movie_info

        media_info_view.refresh("/folder/without-valid-nfo")

        empty_labels = [
            label
            for label in media_info_view.findChildren(QLabel)
            if label.text() == media_info_view.lang.ui.media_info.empty_nfo
        ]
        assert media_info_view.movie_info is None
        assert not media_info_view._section_build_timer.isActive()
        assert media_info_view.scroll_content_widget.section_widgets_by_id == {}
        assert len(empty_labels) == 1

    def test_build_from_movie_info(self, media_info_view, mock_nfo_data, qtbot):
        media_info_view.build_from_movie_info(mock_nfo_data)

        # Verify some UI elements were created
        def check_plot_text():
            assert (
                media_info_view.plot_section.get_plot_text().toPlainText()
                == mock_nfo_data["plot"]
            )

        qtbot.waitUntil(check_plot_text)

        # Check if title label was updated
        # The title is in a label inside common_section.
        labels = media_info_view.findChildren(QLabel)
        titles = [
            label.text()
            for label in labels
            if str(mock_nfo_data["title"]) in label.text()
        ]
        assert len(titles) > 0

        assert media_info_view.movie_info == mock_nfo_data
        assert media_info_view.movie_info is not mock_nfo_data

    def test_empty_metadata_transitions_should_remove_placeholder_and_cancel_pending_build(
        self, media_info_view, mock_nfo_data, qtbot
    ):
        media_info_view.build_from_movie_info(mock_nfo_data)
        assert media_info_view._section_build_timer.isActive()

        media_info_view.clear_nfo()
        media_info_view.clear_nfo()
        qtbot.wait(200)

        assert media_info_view.movie_info is None
        assert not media_info_view._section_build_timer.isActive()
        assert media_info_view.scroll_content_widget.section_widgets_by_id == {}
        assert media_info_view.scroll_content_widget.section_layout.count() == 1
        assert (
            media_info_view.scroll_content_widget.section_layout.itemAt(0)
            .widget()
            .text()
            == media_info_view.lang.ui.media_info.empty_nfo
        )

        media_info_view.build_from_movie_info(mock_nfo_data)
        qtbot.waitUntil(
            lambda: (
                media_info_view.plot_section.get_plot_text().toPlainText()
                == mock_nfo_data["plot"]
            )
        )

        assert not any(
            label.text() == media_info_view.lang.ui.media_info.empty_nfo
            for label in media_info_view.findChildren(QLabel)
        )

    def test_replacing_movie_info_before_render_should_show_latest_data(
        self, media_info_view, mock_nfo_data, qtbot
    ):
        next_movie_info = {**mock_nfo_data, "plot": "Latest plot"}
        media_info_view.set_movie_info(mock_nfo_data)
        media_info_view.build_from_movie_info(next_movie_info)

        qtbot.waitUntil(
            lambda: (
                media_info_view.plot_section.get_plot_text().toPlainText()
                == "Latest plot"
            )
        )

        assert media_info_view.movie_info == next_movie_info
        assert media_info_view.movie_info is not next_movie_info

    def test_in_place_parser_cache_mutation_should_refresh_rendered_sections(
        self, media_info_view, mock_nfo_data, qtbot
    ):
        movie_info = deepcopy(mock_nfo_data)
        media_info_view.set_movie_info(movie_info)

        def actor_is_rendered(actor_name: str) -> bool:
            table = media_info_view.actors_section.actors_table_widget
            return table is not None and any(
                table.model.data(table.model.index(row, 1)) == actor_name
                for row in range(table.model.rowCount())
            )

        qtbot.waitUntil(lambda: actor_is_rendered("Actor A"))
        movie_info["actors"][0]["name"] = "Updated Actor"
        media_info_view.set_movie_info(movie_info)

        qtbot.waitUntil(lambda: actor_is_rendered("Updated Actor"))

        assert media_info_view.movie_info["actors"][0]["name"] == "Updated Actor"
        assert media_info_view.movie_info is not movie_info

    def test_toolbar_should_track_visibility_across_empty_and_view_mode_changes(
        self, media_info_view, mock_nfo_data, qtbot
    ):
        common_button = media_info_view.toolbar_widget.section_toggle_buttons_by_id[
            "section_common"
        ]
        common_button.click()
        assert common_button.isChecked()

        media_info_view.build_from_movie_info(mock_nfo_data)
        qtbot.waitUntil(
            lambda: media_info_view.section_widgets.get("section_common") is not None
        )
        common_section = media_info_view.section_widgets["section_common"]
        common_button.click()
        assert common_section.isHidden()
        assert not common_button.isChecked()

        media_info_view.set_view_mode("image_list")
        qtbot.waitUntil(
            lambda: (
                "section_videos"
                not in media_info_view.scroll_content_widget.section_widgets_by_id
            )
        )
        common_button = media_info_view.toolbar_widget.section_toggle_buttons_by_id[
            "section_common"
        ]
        assert not common_button.isChecked()
        image_list_section_ids = sorted(
            (
                section_id
                for section_id, section_widget in media_info_view.section_widgets.items()
                if media_info_view.media_info_layout.indexOf(section_widget) >= 0
            ),
            key=lambda section_id: media_info_view.media_info_layout.indexOf(
                media_info_view.section_widgets[section_id]
            ),
        )
        assert image_list_section_ids == [
            "section_common",
            "section_plot",
            "section_ids",
            "section_actors",
        ]

        media_info_view.set_view_mode("media_info")
        qtbot.waitUntil(
            lambda: (
                "section_videos"
                in media_info_view.scroll_content_widget.section_widgets_by_id
            )
        )
        assert not media_info_view.toolbar_widget.section_toggle_buttons_by_id[
            "section_common"
        ].isChecked()

        ordered_section_ids = sorted(
            (
                section_id
                for section_id, section_widget in media_info_view.section_widgets.items()
                if media_info_view.media_info_layout.indexOf(section_widget) >= 0
            ),
            key=lambda section_id: media_info_view.media_info_layout.indexOf(
                media_info_view.section_widgets[section_id]
            ),
        )
        assert ordered_section_ids == [
            "section_common",
            "section_plot",
            "section_ids",
            "section_videos",
            "section_audios",
            "section_subtitles",
            "section_actors",
        ]
        spacer_count = sum(
            media_info_view.media_info_layout.itemAt(index).spacerItem() is not None
            for index in range(media_info_view.media_info_layout.count())
        )
        assert spacer_count == 1

        next_movie_info = {**mock_nfo_data, "title": "Next Movie"}
        media_info_view.set_movie_info(next_movie_info)
        qtbot.waitUntil(
            lambda: not media_info_view.section_widgets["section_common"].isHidden()
        )
        assert media_info_view.toolbar_widget.section_toggle_buttons_by_id[
            "section_common"
        ].isChecked()

    def test_toggle_section(self, media_info_view, mock_nfo_data, qtbot):
        media_info_view.build_from_movie_info(mock_nfo_data)

        # Common section should be built and visible by default
        qtbot.waitUntil(
            lambda: media_info_view.section_widgets.get("section_common") is not None
        )
        common_widget = media_info_view.section_widgets.get("section_common")
        assert common_widget is not None
        assert not common_widget.isHidden()

        media_info_view._toggle_section("section_common")
        assert common_widget.isHidden()

        media_info_view._toggle_section("section_common")
        assert not common_widget.isHidden()

    def test_play_video_signal(self, media_info_view, mock_nfo_data, qtbot):
        media_info_view.build_from_movie_info(mock_nfo_data)

        with qtbot.waitSignal(media_info_view.info_play_video_btn_clicked) as blocker:
            media_info_view.play_video()

        assert blocker.args[0].data is None

    def test_apply_theme_should_style_built_children_without_mutating_global_config(
        self, media_info_view, mock_nfo_data, qtbot, monkeypatch
    ):
        media_info_view.build_from_movie_info(mock_nfo_data)
        original_config = APP_THEME.config
        original_font_family = original_config.font_family_default
        original_font_size = original_config.font_size_base
        monkeypatch.setattr(APP_THEME, "config", deepcopy(APP_THEME.config))
        APP_THEME.config.font_family_default = "Arial"
        APP_THEME.config.font_size_base = 14

        qtbot.waitUntil(
            lambda: media_info_view.section_widgets.get("section_common") is not None
        )

        with patch.object(
            APP_THEME, "refresh_theme", wraps=APP_THEME.refresh_theme
        ) as mock_refresh:
            with patch.object(
                media_info_view.common_section,
                "apply_theme",
                wraps=media_info_view.common_section.apply_theme,
            ) as mock_child_theme:
                media_info_view.apply_theme()
                mock_child_theme.assert_called()

            mock_refresh.assert_called()
            assert media_info_view.font().pixelSize() == 14
            assert media_info_view.common_section.styleSheet() != ""

        assert original_config.font_family_default == original_font_family
        assert original_config.font_size_base == original_font_size
