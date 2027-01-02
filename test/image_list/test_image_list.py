from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage

from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.image_list import image_decode_worker
from MyVideoExplorer.image_list.image_list import ImageList
from MyVideoExplorer.image_list.image_list_view import ImageListView
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil


class TestImageList:
    @pytest.fixture
    def image_list(self, qtbot):
        file_util = MagicMock(spec=FileUtil)
        settings = MagicMock()
        settings.settings_data_model.media_configs = []
        nfo_parse_util = MagicMock(spec=NfoParseUtil)
        nfo_parse_util.parse_nfo_folder.return_value = {}

        view = MagicMock(spec=ImageListView)
        file_list = MagicMock(spec=FileList)
        mock_log = MagicMock()
        str_util = MagicMock(spec=StrUtil)

        il = ImageList(
            file_util,
            settings,
            nfo_parse_util,
            str_util,
            view,
            file_list,
            mock_log,
            LangEn(),
        )
        il.build()
        qtbot.addWidget(il)
        return il

    def test_initialization_should_start_with_no_images(self, image_list):
        assert image_list.selected_image_index == -1
        assert image_list.images == []

    def test_build_with_media_folder_should_not_show_loading_text(
        self, image_list, tmp_path
    ):
        image_list.settings.settings_data_model.media_configs = [
            {"path": str(tmp_path)}
        ]

        image_list.build()

        image_list.image_list_view.show_loading_state.assert_not_called()

    def test_update_image_from_folder_should_load_images_and_poster(
        self, image_list, tmp_path, qtbot
    ):
        image_list.file_util.get_images_from_folder.return_value = (
            ["img1.jpg", "img2.jpg"],
            "img1.jpg",
        )

        image_list.update_image_from_folder(str(tmp_path))
        qtbot.waitUntil(
            lambda: image_list.selected_image_path == "img1.jpg",
            timeout=2000,
        )

        assert image_list.images == ["img1.jpg", "img2.jpg"]
        assert image_list.selected_image_path == "img1.jpg"
        image_list.image_list_view.load_qimage.assert_called_with("img1.jpg", None)
        image_list.nfo_parse_util.parse_nfo_folder.assert_called_with(str(tmp_path))
        image_list.image_list_view.show_loading_state.assert_not_called()
        image_list.image_list_view.build_nfo.assert_called_with({})

    def test_update_image_from_missing_folder_should_show_rescan_message(
        self, image_list, monkeypatch
    ):
        monkeypatch.setattr("pathlib.Path.is_dir", lambda _path: False)
        image_list.image_list_view.show_empty_state.reset_mock()

        image_list.update_image_from_folder("/missing/movie")

        image_list.image_list_view.show_empty_state.assert_called_once()
        message = image_list.image_list_view.show_empty_state.call_args.args[0]
        assert "missing or inaccessible" in message
        assert "Settings → Media" in message
        image_list.file_util.get_images_from_folder.assert_not_called()
        image_list.nfo_parse_util.parse_nfo_folder.assert_not_called()
        assert image_list.selected_image_path == ""
        assert image_list.images == []

    def test_update_image_from_folder_without_images_should_clear_preview_and_nfo(
        self, image_list, monkeypatch, tmp_path, qtbot
    ):
        monkeypatch.setattr(FileUtils, "is_dir_accessible", lambda _path: True)
        image_list.file_util.get_images_from_folder.return_value = ([], "")
        image_list.image_list_view.show_empty_state.reset_mock()

        image_list.update_image_from_folder(str(tmp_path))
        qtbot.waitUntil(
            lambda: image_list.image_list_view.show_empty_state.called,
            timeout=2000,
        )

        image_list.image_list_view.show_empty_state.assert_called_once_with()
        assert image_list.selected_image_path == ""
        assert image_list.selected_image_index == -1
        assert image_list.images == []

    def test_update_image_from_empty_folder_without_media_roots_should_clear_nfo(
        self, image_list
    ):
        image_list.image_list_view.show_empty_state.reset_mock()

        image_list.update_image_from_folder("")

        image_list.image_list_view.show_empty_state.assert_called_once()

    def test_build_nfo_without_metadata_should_forward_completed_empty_result(
        self, image_list
    ):
        image_list.nfo_parse_util.parse_nfo_folder.return_value = None

        image_list.build_nfo("/media/movie")

        image_list.image_list_view.build_nfo.assert_called_once_with(None)

    def test_request_next_image_should_emit_selection_signal(self, image_list, qtbot):
        image_list.images = ["img1.jpg", "img2.jpg"]
        image_list.selected_image_index = 0

        with qtbot.waitSignal(image_list.image_selected_intent) as blocker:
            image_list.request_next_image(1)
        qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)

        assert blocker.args[0].data == "img2.jpg"
        assert image_list.selected_image_index == 1
        assert image_list.selected_image_path == "img2.jpg"
        assert image_list.image_list_view.load_qimage.call_args.args[0] == "img2.jpg"

    def test_request_next_image_should_not_decode_preview_synchronously(
        self, image_list
    ):
        image_list.images = ["img1.jpg", "img2.jpg"]
        image_list.selected_image_index = 0

        image_list.request_next_image(1)

        image_list.image_list_view.load_pixmap.assert_not_called()

    def test_request_next_image_should_not_show_loading_text_for_local_file(
        self, image_list, qtbot
    ):
        image_list.images = ["img1.jpg"]

        image_list.request_next_image()
        qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)

        image_list.image_list_view.show_loading_state.assert_not_called()

    def test_request_next_image_should_keep_ui_responsive_during_decode(
        self, image_list, monkeypatch, qtbot
    ):
        decode_started = threading.Event()
        release_decode = threading.Event()
        ui_callback_ran = threading.Event()
        image_list.images = ["img1.jpg", "img2.jpg"]
        image_list.selected_image_index = 0

        def delayed_decode(_image_path):
            decode_started.set()
            release_decode.wait(2)
            return QImage(2, 2, QImage.Format.Format_RGB32)

        monkeypatch.setattr(image_decode_worker, "QImage", delayed_decode)
        QTimer.singleShot(0, ui_callback_ran.set)
        try:
            image_list.request_next_image(1)
            assert decode_started.wait(1)
            qtbot.waitUntil(ui_callback_ran.is_set, timeout=1000)
        finally:
            release_decode.set()

        qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)

    def test_stale_decode_should_not_replace_a_newer_image(
        self, image_list, monkeypatch, qtbot
    ):
        slow_decode_started = threading.Event()
        release_slow_decode = threading.Event()
        real_qimage = QImage
        image_list.images = ["slow.jpg", "current.jpg"]
        image_list.selected_image_index = -1

        def delayed_decode(image_path):
            if image_path == "slow.jpg":
                slow_decode_started.set()
                release_slow_decode.wait(2)
            return real_qimage(2, 2, real_qimage.Format.Format_RGB32)

        monkeypatch.setattr(image_decode_worker, "QImage", delayed_decode)
        try:
            image_list.request_next_image(1)
            assert slow_decode_started.wait(1)
            image_list.request_next_image(1)
            qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)
            assert (
                image_list.image_list_view.load_qimage.call_args.args[0]
                == "current.jpg"
            )
        finally:
            release_slow_decode.set()

        qtbot.waitUntil(lambda: not image_list._retained_image_decodes)
        assert [
            call.args[0]
            for call in image_list.image_list_view.load_qimage.call_args_list
        ] == ["current.jpg"]

    def test_image_selection_should_not_rescan_the_loaded_folder(
        self, image_list, monkeypatch
    ):
        image_list.images = ["/media/movie/first.jpg", "/media/movie/second.jpg"]
        image_list.selected_image_path = image_list.images[0]
        image_list.selected_image_index = 0
        image_list.image_selected_intent.connect(
            lambda payload: image_list.update_image_from_item(payload.data)
        )
        scan = MagicMock()
        monkeypatch.setattr(image_list, "_start_image_scan", scan)

        image_list.request_next_image(1)

        scan.assert_not_called()

    def test_external_selection_should_reuse_an_image_in_the_loaded_folder(
        self, image_list, monkeypatch, qtbot
    ):
        image_list.setProperty("current_folder", "C:/media/movie")
        image_list.images = [
            "C:/media/movie/first.jpg",
            "C:/media/movie/second.jpg",
        ]
        image_list.selected_image_path = image_list.images[0]
        image_list.selected_image_index = 0
        scan = MagicMock()
        monkeypatch.setattr(image_list, "_start_image_scan", scan)

        image_list.update_image_from_item("C:/media/movie/SECOND.jpg")
        qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)

        scan.assert_not_called()
        assert image_list.selected_image_index == 1
        assert image_list.selected_image_path == "C:/media/movie/second.jpg"

    def test_request_next_image_should_wrap_to_first_on_last_index(
        self, image_list, qtbot
    ):
        image_list.images = ["img1.jpg", "img2.jpg"]
        image_list.selected_image_index = 1

        image_list.request_next_image(1)
        qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)

        assert image_list.selected_image_index == 0
        assert image_list.selected_image_path == "img1.jpg"

    @pytest.mark.parametrize(
        ("selected_index", "step", "expected_index"),
        [
            (1, -1, 0),
            (1, 5, 0),
            (-1, 1, 0),
            (-1, -1, 2),
            (-1, 2, 1),
            (-1, -2, 1),
        ],
    )
    def test_request_next_image_with_arbitrary_step_should_wrap_from_selection(
        self, image_list, qtbot, selected_index, step, expected_index
    ):
        emitted = []
        image_list.image_selected_intent.connect(emitted.append)
        image_list.images = ["img1.jpg", "img2.jpg", "img3.jpg"]
        image_list.selected_image_index = selected_index

        image_list.request_next_image(step)
        qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)

        assert image_list.selected_image_index == expected_index
        assert image_list.selected_image_path == image_list.images[expected_index]
        assert [payload.data for payload in emitted] == [
            image_list.images[expected_index]
        ]
        assert (
            image_list.image_list_view.load_qimage.call_args.args[0]
            == image_list.images[expected_index]
        )

    def test_request_next_image_with_single_image_should_emit_same_selection(
        self, image_list, qtbot
    ):
        emitted = []
        image_list.image_selected_intent.connect(emitted.append)
        image_list.images = ["only.jpg"]

        image_list.request_next_image(-7)
        qtbot.waitUntil(lambda: image_list.image_list_view.load_qimage.called)

        assert image_list.selected_image_index == 0
        assert image_list.selected_image_path == "only.jpg"
        assert [payload.data for payload in emitted] == ["only.jpg"]

    def test_request_next_image_without_images_should_not_emit_selection(
        self, image_list
    ):
        emitted = []
        image_list.image_selected_intent.connect(emitted.append)

        image_list.request_next_image(1)

        assert emitted == []
        assert image_list.selected_image_index == -1
        assert image_list.selected_image_path == ""

    def test_refresh_same_folder_without_force_should_not_reload(
        self, image_list, monkeypatch, qtbot
    ):
        monkeypatch.setattr(FileUtils, "is_dir_accessible", lambda _path: True)
        image_list.file_util.get_images_from_folder.return_value = (["poster.jpg"], "")

        image_list.refresh("/media/movie")
        image_list.refresh("/media/movie")
        qtbot.waitUntil(
            lambda: image_list.selected_image_path == "poster.jpg",
            timeout=2000,
        )

        image_scan_call = image_list.file_util.get_images_from_folder.call_args
        assert image_scan_call.args == ("/media/movie",)
        assert callable(image_scan_call.kwargs["cancellation_probe"])

    def test_forced_same_folder_refresh_should_preserve_or_replace_removed_selection(
        self, image_list, monkeypatch, qtbot
    ):
        monkeypatch.setattr(FileUtils, "is_dir_accessible", lambda _path: True)
        image_list.file_util.get_images_from_folder.side_effect = [
            (["poster.jpg", "selected.jpg"], "poster.jpg"),
            (["poster.jpg", "selected.jpg", "added.jpg"], "added.jpg"),
            (["poster.jpg", "added.jpg"], "added.jpg"),
        ]
        image_list.refresh("/media/movie")
        qtbot.waitUntil(
            lambda: image_list.selected_image_path == "poster.jpg",
            timeout=2000,
        )
        image_list.selected_image_index = 1
        image_list.selected_image_path = "selected.jpg"

        image_list.refresh("/media/movie", force=True)
        qtbot.waitUntil(
            lambda: (
                image_list.images
                == [
                    "poster.jpg",
                    "selected.jpg",
                    "added.jpg",
                ]
            ),
            timeout=2000,
        )

        assert image_list.images == ["poster.jpg", "selected.jpg", "added.jpg"]
        assert image_list.selected_image_path == "selected.jpg"

        image_list.refresh("/media/movie", force=True)
        qtbot.waitUntil(
            lambda: image_list.images == ["poster.jpg", "added.jpg"],
            timeout=2000,
        )

        assert image_list.images == ["poster.jpg", "added.jpg"]
        assert image_list.selected_image_path == "added.jpg"
        assert image_list.selected_image_index == 1

    def test_update_image_from_item_should_scan_asynchronously(
        self, image_list, tmp_path, qtbot
    ):
        image_path = tmp_path / "selected.jpg"
        image_path.touch()
        image_list.file_util.is_image_file.return_value = True
        image_list.file_util.get_images_from_folder.return_value = (
            [str((tmp_path / "poster.jpg").resolve()), str(image_path.resolve())],
            str((tmp_path / "poster.jpg").resolve()),
        )

        image_list.update_image_from_item(str(image_path.resolve()))
        qtbot.waitUntil(
            lambda: image_list.selected_image_path == str(image_path.resolve()),
            timeout=2000,
        )

        assert image_list.selected_image_index == 1
        image_list.image_list_view.load_qimage.assert_called_with(
            str(image_path.resolve()), None
        )

    def test_set_selected_image_should_clear_on_empty_path(self, image_list):
        image_list.set_selected_image("")
        assert image_list.selected_image_path == ""
        image_list.image_list_view.load_pixmap.assert_called_with(None)

    def test_clear_selection_during_scan_should_ignore_stale_result(
        self, image_list, monkeypatch, qtbot
    ):
        monkeypatch.setattr(FileUtils, "is_dir_accessible", lambda _path: True)
        scan_started = threading.Event()
        finish_scan = threading.Event()

        def get_images_from_folder(_folder_path, cancellation_probe=None):
            scan_started.set()
            assert finish_scan.wait(timeout=2)
            return ["stale.jpg"], ""

        image_list.file_util.get_images_from_folder.side_effect = get_images_from_folder
        image_list.update_image_from_folder("/media/old")
        assert scan_started.wait(timeout=2)

        image_list.set_selected_image("")
        finish_scan.set()
        qtbot.waitUntil(lambda: not image_list._retained_image_scans, timeout=2000)
        qtbot.wait(10)

        assert image_list.images == []
        assert image_list.selected_image_index == -1
        assert image_list.selected_image_path == ""

    def test_close_image_scans_should_return_overdue_workers(self, image_list):
        worker = MagicMock()
        worker.isRunning.return_value = True
        worker.wait.return_value = False
        image_list._retained_image_scans.add(worker)

        overdue = image_list.close_image_scans(timeout_ms=1)

        worker.cancel.assert_called_once_with()
        assert overdue == (worker,)
        assert worker in image_list._retained_image_scans

    def test_nfo_processing_should_leave_gui_heartbeat_responsive(
        self, image_list, monkeypatch, tmp_path, qtbot
    ):
        monkeypatch.setattr(FileUtils, "is_dir_accessible", lambda _path: True)
        image_list.file_util.get_images_from_folder.return_value = (
            ["poster.jpg"],
            "poster.jpg",
        )
        parse_started = threading.Event()
        release_parse = threading.Event()
        parse_times = []

        def delayed_parse(_folder_path):
            parse_times.append(("start", time.perf_counter()))
            parse_started.set()
            assert release_parse.wait(timeout=2)
            parse_times.append(("finish", time.perf_counter()))
            return {"title": "Responsive Movie"}

        image_list.nfo_parse_util.parse_nfo_folder.side_effect = delayed_parse
        heartbeat_times = []
        heartbeat_timer = QTimer(image_list)
        heartbeat_timer.timeout.connect(
            lambda: heartbeat_times.append(time.perf_counter())
        )
        heartbeat_timer.start(1)
        release_timer = threading.Timer(0.2, release_parse.set)
        release_timer.start()

        try:
            image_list.update_image_from_folder(str(tmp_path))
            qtbot.waitUntil(parse_started.is_set, timeout=2000)
            qtbot.waitUntil(release_parse.is_set, timeout=2000)
            qtbot.waitUntil(lambda: not image_list._retained_image_scans, timeout=2000)
        finally:
            release_parse.set()
            release_timer.join()
            heartbeat_timer.stop()

        started_at = parse_times[0][1]
        finished_at = parse_times[1][1]
        assert any(
            started_at < heartbeat < finished_at for heartbeat in heartbeat_times
        )

    def test_failed_scan_should_clear_previous_image_model(
        self, image_list, monkeypatch, qtbot
    ):
        monkeypatch.setattr(FileUtils, "is_dir_accessible", lambda _path: True)
        image_list.images = ["old.jpg"]
        image_list.selected_image_index = 0
        image_list.selected_image_path = "old.jpg"
        image_list.file_util.get_images_from_folder.side_effect = RuntimeError(
            "scan failed"
        )

        image_list.update_image_from_folder("/media/new")
        qtbot.waitUntil(lambda: image_list._active_image_scan is None, timeout=2000)

        assert image_list.images == []
        assert image_list.selected_image_index == -1
        assert image_list.selected_image_path == ""
        image_list.image_list_view.show_empty_state.assert_called_with(
            "Unable to load images from this folder.\n"
            "Check that the folder is accessible and try again."
        )

    def test_apply_theme_should_propagate_to_view(self, image_list):
        image_list.apply_theme()
        image_list.image_list_view.apply_theme.assert_called_once()
