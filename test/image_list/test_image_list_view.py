from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QWidget

from MyVideoExplorer.app.app_signals_model import SignalFlow, SignalPayload
from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.image_list.image_list_view import ImageListView
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil


class TestImageListView:
    @pytest.fixture
    def image_list_view(self, qtbot):
        str_util = MagicMock(spec=StrUtil)
        nfo_parse_util = MagicMock(spec=NfoParseUtil)
        mock_log = MagicMock()
        side_view = MediaInfoSideView(nfo_parse_util, str_util, mock_log, lang=LangEn())
        file_list = MagicMock(spec=FileList)
        file_list.build.return_value = QWidget()
        view = ImageListView(str_util, side_view, file_list, mock_log)
        view.build()
        qtbot.addWidget(view)
        return view

    def test_initialization(self, image_list_view):
        assert image_list_view.preview_widget is not None
        assert image_list_view.title_widget is not None
        assert image_list_view.media_info_side_view is not None

    def test_title_is_above_preview_and_side_by_side_info(self, image_list_view):
        main_layout = image_list_view.content_container.layout()
        assert main_layout.itemAt(0).widget() is image_list_view.title_widget
        title_label = image_list_view.title_widget.title_label
        assert title_label.minimumHeight() >= title_label.fontMetrics().height() + 16

        preview_and_info = main_layout.itemAt(1).widget()
        preview_and_info_layout = preview_and_info.layout()
        assert (
            preview_and_info_layout.itemAt(0).widget() is image_list_view.preview_widget
        )
        assert (
            preview_and_info_layout.itemAt(1).widget()
            is image_list_view.media_info_side_view
        )

    def test_title_play_button_emits_play_request(self, image_list_view, qtbot):
        title_widget = image_list_view.title_widget
        actions_layout = title_widget.actions_layout
        assert actions_layout.itemAt(0).widget() is title_widget.help_icon
        assert actions_layout.itemAt(1).spacerItem() is not None
        assert actions_layout.itemAt(2).widget() is title_widget.play_video_button
        assert title_widget.play_video_button.width() > 28
        assert title_widget.play_video_button.width() < 60
        actions_widget_width = title_widget.actions_widget.width()
        assert actions_widget_width >= (
            title_widget.help_icon.width()
            + title_widget.play_video_button.minimumWidth()
            + 24
        )
        with qtbot.waitSignal(image_list_view.play_video_requested):
            title_widget.play_video_button.click()

    def test_enabled_player_buttons_follow_default_play_button(
        self, image_list_view, qtbot
    ):
        title_widget = image_list_view.title_widget
        title_widget.set_video_players(
            [
                {
                    "id": "vlc",
                    "label": "VLC",
                    "executable": "C:/Apps/vlc.exe",
                    "show_icon": True,
                },
                {
                    "id": "mpc_qt",
                    "label": "MPC-QT",
                    "executable": "C:/Apps/mpc-qt.exe",
                    "show_icon": False,
                },
            ]
        )

        assert set(title_widget._player_buttons) == {"vlc"}
        vlc_button = title_widget._player_buttons["vlc"]
        assert vlc_button.property("preserve_custom_style")
        assert "background: transparent" in vlc_button.styleSheet()
        assert "border: none" in vlc_button.styleSheet()
        assert title_widget.actions_layout.itemAt(3).widget() is vlc_button
        with qtbot.waitSignal(title_widget.video_player_requested) as emitted:
            title_widget._player_buttons["vlc"].click()
        assert emitted.args == ["vlc"]

    def test_collapsing_meta_gives_width_to_preview(self, image_list_view, qtbot):
        image_list_view.resize(1000, 600)
        image_list_view.show()
        qtbot.waitUntil(lambda: image_list_view.preview_widget.width() > 0)
        preview = image_list_view.preview_widget
        nfo = image_list_view.media_info_side_view.side_content_widget.nfo_widget
        preview_width = preview.width()
        nfo_width = nfo.width()

        image_list_view.media_info_side_view.side_content_widget.meta_collapse_button.click()
        qtbot.waitUntil(lambda: preview.width() > preview_width)

        assert nfo.width() == nfo_width

    def test_build_should_be_idempotent_and_forward_events_once(self, image_list_view):
        forwarded = []
        image_list_view.wheel_step.connect(forwarded.append)
        payload = SignalPayload(
            data=-1,
            sender="ImageLabel",
            name="Wheel Step",
            description="Test wheel event",
            flow=SignalFlow.USER_INPUT,
        )

        assert image_list_view.build() is image_list_view
        assert image_list_view.build() is image_list_view
        image_list_view.preview_widget.wheel_step.emit(payload)

        assert len(forwarded) == 1
        assert forwarded[0].data == -1
        assert forwarded[0].sender == "ImageListView"

    @pytest.mark.parametrize(
        ("preview_signal", "view_signal", "expected_name"),
        [
            (
                "context_menu_requested",
                "context_menu_requested",
                "Context Menu Requested",
            ),
            (
                "double_click_requested",
                "double_click_requested",
                "Double Click Requested",
            ),
        ],
    )
    def test_build_twice_should_forward_context_events_once(
        self, image_list_view, preview_signal, view_signal, expected_name
    ):
        forwarded = []
        getattr(image_list_view, view_signal).connect(forwarded.append)
        payload = SignalPayload(
            data=None,
            sender="ImageLabel",
            name="Input Event",
            description="Test mouse event",
            flow=SignalFlow.USER_INPUT,
        )

        image_list_view.build()
        image_list_view.build()
        getattr(image_list_view.preview_widget, preview_signal).emit(payload)

        assert len(forwarded) == 1
        assert forwarded[0].data is None
        assert forwarded[0].sender == "ImageListView"
        assert forwarded[0].name == expected_name
        assert forwarded[0].flow is SignalFlow.USER_INPUT

    def test_load_pixmap_null(self, image_list_view):
        image_list_view.media_info_side_view.build_nfo(
            {"title": "Previous movie", "plot": "Previous plot"}
        )
        assert image_list_view.plot_text.toPlainText() == "Previous plot"
        image_list_view.title_widget.update_title("Previous movie")
        image_list_view.load_pixmap(None)
        assert "No image found." in image_list_view.preview_widget.image_label.text()
        assert image_list_view.title_widget.title_label.text().strip() == ""
        assert (
            not image_list_view.media_info_side_view.side_content_widget._nfo_available
        )
        assert not image_list_view.media_info_side_view.empty_nfo_placeholder_widget.isHidden()
        assert image_list_view.plot_text.toPlainText() == ""

    def test_show_empty_state_should_clear_title_and_nfo(self, image_list_view):
        image_list_view.media_info_side_view.build_nfo(
            {"title": "Previous movie", "plot": "Previous plot"}
        )
        assert image_list_view.plot_text.toPlainText() == "Previous plot"
        image_list_view.title_widget.update_title("Previous movie")
        image_list_view.show_empty_state("Folder has no images")

        assert image_list_view.title_widget.title_label.text().strip() == ""
        assert image_list_view.preview_widget.image_label.text() == (
            "Folder has no images"
        )
        assert (
            not image_list_view.media_info_side_view.side_content_widget._nfo_available
        )
        assert not image_list_view.media_info_side_view.empty_nfo_placeholder_widget.isHidden()
        assert image_list_view.plot_text.toPlainText() == ""

    def test_build_nfo_without_metadata_should_clear_sidebar(self, image_list_view):
        image_list_view.media_info_side_view.build_nfo(
            {"title": "Previous movie", "plot": "Previous plot"}
        )
        assert image_list_view.plot_text.toPlainText() == "Previous plot"

        image_list_view.build_nfo(None)

        assert (
            not image_list_view.media_info_side_view.side_content_widget._nfo_available
        )
        assert not image_list_view.media_info_side_view.empty_nfo_placeholder_widget.isHidden()
        assert image_list_view.plot_text.toPlainText() == ""

    def test_load_pixmap_valid(self, image_list_view):
        # We need a small real image or a mock that QPixmap can handle.
        # Let's try to mock QPixmap to return not null.
        with patch(
            "MyVideoExplorer.image_list.image_preview_widget.QPixmap"
        ) as mock_pixmap:
            real_pixmap = QPixmap(1, 1)
            mock_pixmap.return_value = real_pixmap
            image_list_view.load_pixmap("/path/to/image.jpg")
            assert (
                image_list_view.title_widget.title_label.text() == "to"
            )  # Based on pathlib.Path(image_path).parent.name
            assert (
                "Image Preview Usage:"
                in image_list_view.title_widget.help_icon.toolTip()
            )
            assert image_list_view.preview_widget._pixmap is not None

    def test_built_widgets_should_use_injected_image_list_strings(self, qtbot):
        lang = LangEn()
        lang.ui.image_list.no_image_found = "Custom empty preview"
        lang.ui.image_list.loading = "Custom preview loading"
        lang.ui.image_list.tooltip = "Custom preview instructions"
        lang.ui.image_list.play_video = "Start default player"
        lang.ui.image_list.play_with = "Launch with {label}"

        str_util = MagicMock(spec=StrUtil)
        nfo_parse_util = MagicMock(spec=NfoParseUtil)
        mock_log = MagicMock()
        side_view = MediaInfoSideView(nfo_parse_util, str_util, mock_log, lang=lang)
        file_list = MagicMock(spec=FileList)
        file_list.build.return_value = QWidget()
        view = ImageListView(str_util, side_view, file_list, mock_log, lang=lang)
        qtbot.addWidget(view)
        view.build()

        assert view.title_widget.help_icon.toolTip() == "Custom preview instructions"
        assert view.title_widget.play_video_button.toolTip() == "Start default player"
        view.title_widget.set_video_players(
            [
                {
                    "id": "vlc",
                    "label": "VLC",
                    "executable": "C:/Apps/vlc.exe",
                    "show_icon": True,
                }
            ]
        )
        player_button = view.title_widget._player_buttons["vlc"]
        assert player_button.toolTip() == "Launch with VLC"
        assert player_button.accessibleName() == "Launch with VLC"

        view.show_loading_state()
        assert view.preview_widget.image_label.text() == "Custom preview loading"
        view.show_empty_state()
        assert view.preview_widget.image_label.text() == "Custom empty preview"

    def test_clear_nfo(self, image_list_view):
        with patch.object(
            image_list_view.media_info_side_view, "clear_nfo"
        ) as mock_clear:
            image_list_view.clear_nfo()
            mock_clear.assert_called_once()

    def test_build_nfo(self, image_list_view):
        nfo = {"title": "Movie"}
        with patch.object(
            image_list_view.media_info_side_view, "build_nfo"
        ) as mock_build:
            image_list_view.build_nfo(nfo)
            mock_build.assert_called_with(nfo)

    def test_apply_theme(self, image_list_view):
        with patch.object(image_list_view.media_info_side_view, "apply_theme") as apply:
            with patch.object(
                APP_THEME, "refresh_theme", wraps=APP_THEME.refresh_theme
            ) as refresh:
                image_list_view.apply_theme()

        refresh.assert_called_once_with(image_list_view)
        apply.assert_called_once()
        assert image_list_view.font().family() == APP_THEME.config.font_family_default

    def test_apply_theme_when_not_refreshing_should_use_theme_manager(
        self, image_list_view
    ):
        with patch.object(
            APP_THEME, "refresh_theme", wraps=APP_THEME.refresh_theme
        ) as refresh:
            image_list_view.apply_theme()

        refresh.assert_called_once_with(image_list_view)

    def test_show_loading_state(self, image_list_view):
        image_list_view.show_loading_state("Test Loading Message")
        assert "Loading..." in image_list_view.preview_widget.image_label.text()
        assert (
            "Test Loading Message" in image_list_view.preview_widget.image_label.text()
        )
