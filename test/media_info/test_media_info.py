from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info import MediaInfo
from MyVideoExplorer.media_info.media_info_view import MediaInfoView
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil


class TestMediaInfo:
    @pytest.fixture
    def media_info(self, qtbot):
        nfo_parse_util = MagicMock(spec=NfoParseUtil)
        str_util = MagicMock(spec=StrUtil)
        mock_log = MagicMock()
        view = MediaInfoView(nfo_parse_util, str_util, mock_log, LangEn())
        side_view = MediaInfoSideView(nfo_parse_util, str_util, mock_log, lang=LangEn())

        mi = MediaInfo(view, side_view, mock_log)
        mi.build()
        qtbot.addWidget(mi)
        return mi

    def test_build_should_create_layout_and_views(self, media_info):
        assert media_info.media_info is not None
        assert media_info.media_info_layout is not None
        assert media_info.media_info_layout.indexOf(media_info.media_info_view) >= 0
        media_info.build()
        assert media_info.media_info_layout.count() == 1

    def test_refresh_should_update_path_and_refresh_views(self, media_info):
        with patch.object(media_info.media_info_view, "refresh") as mock_refresh:
            with patch.object(
                media_info.media_info_side_view, "refresh"
            ) as mock_side_refresh:
                media_info.refresh("/test/path", MediaInfoTab.INFO)
                assert media_info.folder_path == "/test/path"
                mock_refresh.assert_called_with(folder_path="/test/path")
                mock_side_refresh.assert_called_with(folder_path="/test/path")

    def test_refresh_should_treat_tab_identity_as_part_of_selection(self, media_info):
        with (
            patch.object(media_info.media_info_view, "refresh") as mock_refresh,
            patch.object(media_info.media_info_side_view, "refresh"),
        ):
            media_info.refresh("/test/path", MediaInfoTab.MEDIA)
            media_info.refresh("/test/path", MediaInfoTab.INFO)

        assert media_info.current_tab_id is MediaInfoTab.INFO
        assert mock_refresh.call_count == 2

    def test_refresh_with_omitted_path_should_preserve_path_and_empty_path_should_clear(
        self, media_info
    ):
        media_info.set_image_path("/test/path/poster.jpg")

        with patch.object(media_info.media_info_view, "refresh"):
            with patch.object(media_info.media_info_side_view, "refresh"):
                media_info.refresh("/test/path", MediaInfoTab.INFO)
                assert media_info.current_image_path == "/test/path/poster.jpg"

                media_info.refresh("/test/path", MediaInfoTab.INFO, image_path="")
                assert media_info.current_image_path == ""

    def test_play_video_signal_forwarding_from_view(self, media_info, qtbot):
        media_info.set_image_path("/test/path/poster.jpg")
        with qtbot.waitSignal(media_info.play_video_requested) as blocker:
            payload = SignalPayload(
                data="stale-child-path",
                sender="Test",
                name="Test",
                description="Test",
                flow=SignalFlow.USER_INPUT,
            )
            media_info.media_info_view.info_play_video_btn_clicked.emit(payload)
        assert blocker.signal_triggered
        assert blocker.args[0].data == "/test/path/poster.jpg"
        assert blocker.args[0].sender == "MediaInfo"

    def test_play_video_signal_forwarding_from_side_view(self, media_info, qtbot):
        with qtbot.waitSignal(media_info.play_video_requested) as blocker:
            payload = SignalPayload(
                data=None,
                sender="Test",
                name="Test",
                description="Test",
                flow=SignalFlow.USER_INPUT,
            )
            media_info.media_info_side_view.info_side_play_video_btn_clicked.emit(
                payload
            )
        assert blocker.signal_triggered

    def test_apply_theme_should_propagate_to_views(self, media_info):
        with patch.object(media_info.media_info_view, "apply_theme") as mock_view_theme:
            with patch.object(
                media_info.media_info_side_view, "apply_theme"
            ) as mock_side_theme:
                media_info.apply_theme()
                mock_view_theme.assert_called()
                mock_side_theme.assert_called()
