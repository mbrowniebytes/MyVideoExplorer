from __future__ import annotations

from threading import Event, Timer
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QTimer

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
        nfo_parse_util.parse_nfo.return_value = None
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

    def test_refresh_should_update_path_and_refresh_views(self, media_info, qtbot):
        nfo_parse_util = media_info.media_info_view.nfo_parse_util
        nfo_parse_util.parse_nfo.return_value = {"title": "Test Movie"}

        media_info.refresh("/test/path", MediaInfoTab.INFO)
        qtbot.waitUntil(lambda: not media_info._retained_nfo_workers, timeout=2000)

        assert media_info.folder_path == "/test/path"
        nfo_parse_util.parse_nfo.assert_called_once_with(folder_path="/test/path")
        assert media_info.media_info_view.movie_info == {"title": "Test Movie"}
        assert media_info.media_info_side_view.current_movie_info == {
            "title": "Test Movie"
        }

    def test_refresh_should_parse_nfo_without_blocking_the_ui(self, media_info, qtbot):
        parse_started = Event()
        release_parse = Event()
        ui_heartbeat = Event()
        nfo_parse_util = media_info.media_info_view.nfo_parse_util

        def delayed_parse(*, folder_path):
            parse_started.set()
            release_parse.wait(2)
            return {"title": f"Loaded {folder_path}"}

        nfo_parse_util.parse_nfo.side_effect = delayed_parse
        release_timer = Timer(0.2, release_parse.set)
        release_timer.start()
        QTimer.singleShot(0, ui_heartbeat.set)
        try:
            media_info.refresh("/test/path", MediaInfoTab.INFO)
            assert not release_parse.is_set()
            qtbot.waitUntil(ui_heartbeat.is_set, timeout=1000)
        finally:
            release_parse.set()
            release_timer.cancel()

        qtbot.waitUntil(lambda: not media_info._retained_nfo_workers, timeout=2000)
        assert parse_started.is_set()
        assert nfo_parse_util.parse_nfo.call_count == 1
        assert media_info.media_info_view.movie_info["title"] == "Loaded /test/path"
        assert (
            media_info.media_info_side_view.current_movie_info["title"]
            == "Loaded /test/path"
        )

    def test_stale_nfo_results_should_not_replace_the_current_folder(
        self, media_info, qtbot
    ):
        old_parse_started = Event()
        release_old_parse = Event()

        def delayed_parse(*, folder_path):
            if folder_path == "/old":
                old_parse_started.set()
                release_old_parse.wait(2)
            return {"title": folder_path}

        media_info.media_info_view.nfo_parse_util.parse_nfo.side_effect = delayed_parse
        try:
            media_info.refresh("/old", MediaInfoTab.INFO)
            assert old_parse_started.wait(1)
            media_info.refresh("/current", MediaInfoTab.INFO)
            qtbot.waitUntil(
                lambda: media_info.media_info_view.movie_info == {"title": "/current"},
                timeout=1000,
            )
        finally:
            release_old_parse.set()

        qtbot.waitUntil(lambda: not media_info._retained_nfo_workers, timeout=2000)
        assert media_info.media_info_view.movie_info == {"title": "/current"}
        assert media_info.media_info_side_view.current_movie_info == {
            "title": "/current"
        }

    def test_shutdown_should_cancel_and_drain_nfo_workers(
        self, media_info, monkeypatch, qtbot
    ):
        parse_started = Event()
        release_parse = Event()

        def delayed_parse(*, folder_path):
            parse_started.set()
            release_parse.wait(2)
            return {"title": folder_path}

        media_info.media_info_view.nfo_parse_util.parse_nfo.side_effect = delayed_parse
        monkeypatch.setattr(media_info, "NFO_WORKER_SHUTDOWN_TIMEOUT_MS", 20)
        media_info.refresh("/test/path", MediaInfoTab.INFO)
        assert parse_started.wait(1)

        try:
            assert not media_info.shutdown_nfo_workers()
        finally:
            release_parse.set()

        qtbot.waitUntil(lambda: not media_info._retained_nfo_workers, timeout=1000)
        assert media_info.media_info_view.movie_info is None

    def test_refresh_should_treat_tab_identity_as_part_of_selection(
        self, media_info, qtbot
    ):
        media_info.refresh("/test/path", MediaInfoTab.MEDIA)
        qtbot.waitUntil(
            lambda: media_info.media_info_view.nfo_parse_util.parse_nfo.call_count == 1,
            timeout=1000,
        )
        media_info.refresh("/test/path", MediaInfoTab.INFO)
        qtbot.waitUntil(lambda: not media_info._retained_nfo_workers, timeout=2000)

        assert media_info.current_tab_id is MediaInfoTab.INFO
        assert media_info.media_info_view.nfo_parse_util.parse_nfo.call_count == 2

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
