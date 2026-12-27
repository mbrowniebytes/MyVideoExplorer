from __future__ import annotations

import threading
import time
from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QDate, QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QPushButton, QToolButton

from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.models.play_history import PlayHistory
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton


class TestMediaInfoSideView:
    @pytest.fixture
    def mock_nfo_data(self):
        return {
            "title": "Test Movie",
            "year": 2024,
            "plot": "A test plot for a test movie.",
            "genres": ["Action", "Sci-Fi"],
            "actors": [{"name": "Actor A", "role": "Hero"}],
            "director": "Director X",
            "rating": 8.5,
            "runtime": 120,
            "ids": [{"site": "imdb", "id": "tt1234567"}],
        }

    @pytest.fixture
    def media_info_side_view(self, qtbot):
        nfo_parse_util = MagicMock(spec=NfoParseUtil)
        str_util = MagicMock(spec=StrUtil)
        str_util.join_strings.side_effect = lambda items: ", ".join(map(str, items))
        mock_log = MagicMock()

        view = MediaInfoSideView(nfo_parse_util, str_util, mock_log, lang=LangEn())
        qtbot.addWidget(view)
        return view

    def test_initialization(self, media_info_side_view):
        assert media_info_side_view.nfo_parse_util is not None

    def test_tag_click_should_reemit_owned_side_view_signal(self, media_info_side_view):
        received = []
        media_info_side_view.tag_clicked.connect(received.append)

        media_info_side_view.side_content_widget.tag_cloud_widget.tag_clicked.emit(
            "Drama"
        )

        assert received == ["Drama"]

    def test_nfo_header_does_not_show_player_buttons(self, media_info_side_view):
        header = media_info_side_view.side_content_widget.header_widget
        assert not header.findChildren(QToolButton, "play_os_default_button")

    def test_last_played_date_edit_includes_calendar_control_width(
        self, media_info_side_view
    ):
        content = media_info_side_view.side_content_widget
        date_edit = content.last_played_date_edit
        expected_width = date_edit.fontMetrics().horizontalAdvance("0000-00-00") + 49

        assert date_edit.width() == expected_width
        content._resize_meta_column()
        assert date_edit.width() == expected_width

    def test_refresh_calls_nfo_parse(self, media_info_side_view, mock_nfo_data):
        media_info_side_view.nfo_parse_util.parse_nfo.return_value = mock_nfo_data

        with patch.object(media_info_side_view, "set_movie_info") as mock_set:
            media_info_side_view.refresh("/some/path")
            media_info_side_view.nfo_parse_util.parse_nfo.assert_called_with(
                folder_path="/some/path"
            )
            mock_set.assert_called_with(mock_nfo_data)

    def test_build_from_movie_info(self, media_info_side_view, mock_nfo_data):
        media_info_side_view.build_from_movie_info(mock_nfo_data)

        # Verify plot text
        assert (
            media_info_side_view.plot_section.get_plot_text().toPlainText()
            == mock_nfo_data["plot"]
        )

        # Verify some labels exist
        from PySide6.QtWidgets import QLabel

        labels = media_info_side_view.findChildren(QLabel)
        texts = [label.text() for label in labels]
        assert any("Score" in t for t in texts)
        assert any("8.5" in t for t in texts)

    def test_clear_nfo(self, media_info_side_view, mock_nfo_data):
        media_info_side_view.set_media_file_path("C:/movies/film.mkv")
        media_info_side_view.build_from_movie_info(mock_nfo_data)
        media_info_side_view.clear_nfo()

        content = media_info_side_view.side_content_widget
        assert not content.meta_widget.isHidden()
        assert content.nfo_widget.isHidden()
        assert media_info_side_view.plot_section.get_plot_text().toPlainText() == ""

    def test_initial_missing_nfo_should_show_history_controls(
        self, media_info_side_view
    ):
        media_info_side_view.set_media_file_path("C:/movies/film.mkv")
        media_info_side_view.set_movie_info(None)

        assert not media_info_side_view.side_content_widget.isHidden()
        assert not media_info_side_view.side_content_widget.meta_widget.isHidden()
        assert media_info_side_view.side_content_widget.nfo_widget.isHidden()
        assert media_info_side_view.plot_section.get_plot_text().toPlainText() == ""

    @pytest.mark.parametrize(
        ("file_path", "movie_info", "meta_visible", "nfo_visible", "panel_visible"),
        [
            (None, None, False, False, False),
            ("C:/movies/film.mkv", None, True, False, True),
            (None, {"title": "Film"}, False, True, True),
            ("C:/movies/film.mkv", {"title": "Film"}, True, True, True),
        ],
    )
    def test_info_columns_should_follow_media_and_nfo_availability(
        self,
        media_info_side_view,
        file_path,
        movie_info,
        meta_visible,
        nfo_visible,
        panel_visible,
    ):
        media_info_side_view.set_media_file_path(file_path)
        media_info_side_view.set_movie_info(movie_info)

        content = media_info_side_view.side_content_widget
        assert content.meta_widget.isHidden() is not meta_visible
        assert content.nfo_widget.isHidden() is not nfo_visible
        assert content.isHidden() is not panel_visible

    def test_direct_metadata_build_should_update_authoritative_state(
        self, media_info_side_view, mock_nfo_data
    ):
        updated_movie_info = {**mock_nfo_data, "plot": "Direct update"}
        media_info_side_view.set_movie_info(mock_nfo_data)

        media_info_side_view.build_from_movie_info(updated_movie_info)
        media_info_side_view.nfo_parse_util.parse_nfo.return_value = mock_nfo_data
        media_info_side_view.refresh("/some/path")

        assert (
            media_info_side_view.plot_section.get_plot_text().toPlainText()
            == (mock_nfo_data["plot"])
        )

    def test_in_place_metadata_mutation_should_refresh_plot(
        self, media_info_side_view, mock_nfo_data
    ):
        media_info_side_view.set_movie_info(mock_nfo_data)
        mock_nfo_data["plot"] = "Updated plot"

        media_info_side_view.set_movie_info(mock_nfo_data)

        assert media_info_side_view.plot_section.get_plot_text().toPlainText() == (
            "Updated plot"
        )

    def test_cleared_metadata_should_be_reapplied_when_same_data_returns(
        self, media_info_side_view, mock_nfo_data
    ):
        media_info_side_view.set_movie_info(mock_nfo_data)
        media_info_side_view.clear_nfo()

        media_info_side_view.set_movie_info(mock_nfo_data)

        assert (
            media_info_side_view.plot_section.get_plot_text().toPlainText()
            == (mock_nfo_data["plot"])
        )
        assert not media_info_side_view.side_content_widget.nfo_widget.isHidden()
        assert not media_info_side_view.side_content_widget.nfo_body_widget.isHidden()

    def test_header_set_collapsed_should_sync_state_without_emitting_toggle_signal(
        self, media_info_side_view
    ):
        header = media_info_side_view.side_content_widget.header_widget
        received = []
        header.collapse_toggled.connect(received.append)

        header.set_collapsed(True)

        assert header.collapse_button.isChecked()
        assert header.title_label.isHidden()
        assert header.collapse_button.text() == "N"
        assert not header.collapse_button.icon().isNull()
        assert (
            header.collapse_button.toolTip()
            == header.lang.ui.media_info_side.expand_nfo
        )
        assert header.collapse_button.accessibleName() == (
            header.lang.ui.media_info_side.expand_nfo
        )
        assert received == []

        header.set_collapsed(False)

        assert not header.collapse_button.isChecked()
        assert not header.title_label.isHidden()
        assert header.collapse_button.text() == ""
        assert not header.collapse_button.icon().isNull()
        assert (
            header.collapse_button.toolTip()
            == header.lang.ui.media_info_side.collapse_nfo
        )
        assert header.collapse_button.accessibleName() == (
            header.lang.ui.media_info_side.collapse_nfo
        )
        assert received == []

    def test_meta_and_nfo_columns_collapse_and_expand(self, media_info_side_view):
        content = media_info_side_view.side_content_widget
        media_info_side_view.set_media_file_path("C:/movies/film.mkv")
        media_info_side_view.build_from_movie_info({"title": "Film"})
        expanded_meta_width = content.meta_widget.width()
        expanded_nfo_width = content.nfo_widget.width()
        expanded_panel_width = media_info_side_view.width()

        content.meta_collapse_button.click()
        assert content.meta_body_widget.isHidden()
        assert content.meta_widget.width() < expanded_meta_width
        assert content.nfo_widget.width() == expanded_nfo_width
        assert media_info_side_view.width() < expanded_panel_width

        content.header_widget.collapse_button.click()

        assert content.nfo_body_widget.isHidden()
        assert content.header_widget.title_label.isHidden()
        assert content.header_widget.collapse_button.text() == "N"
        assert not content.header_widget.collapse_button.icon().isNull()
        assert content.meta_title.isHidden()
        assert content.meta_collapse_button.text() == "M"
        assert not content.meta_collapse_button.icon().isNull()
        assert content.header_widget.collapse_button.width() == 40
        assert content.meta_collapse_button.width() == 40
        assert content.header_widget.collapse_button.height() == 28
        assert content.meta_collapse_button.height() == 28
        assert content.header_widget.collapse_button.iconSize().width() == 16
        assert content.meta_collapse_button.iconSize().width() == 16
        assert (
            content.nfo_widget.width() == content.header_widget.collapse_button.width()
        )

        content.header_widget.collapse_button.click()
        content.meta_collapse_button.click()

        assert not content.meta_body_widget.isHidden()
        assert not content.nfo_body_widget.isHidden()
        assert not content.header_widget.title_label.isHidden()
        assert content.header_widget.collapse_button.text() == ""
        assert not content.header_widget.collapse_button.icon().isNull()
        assert not content.meta_title.isHidden()
        assert content.meta_collapse_button.text() == ""
        assert not content.meta_collapse_button.icon().isNull()
        assert content.header_widget.collapse_button.width() == 40
        assert content.meta_collapse_button.width() == 40
        assert content.nfo_widget.width() == expanded_nfo_width

    def test_play_video_signal(self, media_info_side_view, mock_nfo_data, qtbot):
        media_info_side_view.build_from_movie_info(mock_nfo_data)

        with qtbot.waitSignal(
            media_info_side_view.info_side_play_video_btn_clicked
        ) as blocker:
            media_info_side_view.play_video()

        assert blocker.signal_triggered

    def test_apply_theme(self, media_info_side_view, mock_nfo_data):
        media_info_side_view.build_from_movie_info(mock_nfo_data)
        media_info_side_view.apply_theme()
        assert media_info_side_view.styleSheet() != ""

    def test_play_history_controls_load_and_save(self, qtbot):
        nfo_parse_util = MagicMock(spec=NfoParseUtil)
        str_util = MagicMock(spec=StrUtil)
        history = MagicMock(spec=DbPlayHistory)
        history.get_history.return_value = PlayHistory(3, date(2022, 8, 9))
        history.set_qty_played.return_value = True
        history.set_last_played.return_value = True
        view = MediaInfoSideView(
            nfo_parse_util, str_util, MagicMock(), history, lang=LangEn()
        )
        qtbot.addWidget(view)

        view.set_media_file_path("C:/movies/film.mkv")
        played_spin_box = view.side_content_widget.played_spin_box
        date_edit = view.side_content_widget.last_played_date_edit
        qtbot.waitUntil(lambda: played_spin_box.value() == 3, timeout=1000)

        assert played_spin_box.value() == 3
        assert played_spin_box.alignment() & Qt.AlignmentFlag.AlignRight
        assert played_spin_box.width() >= 90
        assert played_spin_box.lineEdit().width() >= (
            played_spin_box.fontMetrics().horizontalAdvance("1234")
        )
        played_index = view.side_content_widget.meta_body_layout.indexOf(
            played_spin_box
        )
        played_item = view.side_content_widget.meta_body_layout.itemAt(played_index)
        assert played_item is not None
        assert played_item.alignment() & Qt.AlignmentFlag.AlignRight
        assert date_edit.date() == QDate(2022, 8, 9)
        played_spin_box.setValue(4)
        qtbot.waitUntil(lambda: played_spin_box.isEnabled(), timeout=1000)
        date_edit.setDate(QDate(2023, 1, 2))
        qtbot.waitUntil(lambda: date_edit.isEnabled(), timeout=1000)

        history.set_qty_played.assert_called_once_with("C:/movies/film.mkv", 4)
        history.set_last_played.assert_called_once_with(
            "C:/movies/film.mkv", date(2023, 1, 2)
        )
        QTest.keyClick(date_edit, Qt.Key.Key_Delete)
        qtbot.waitUntil(lambda: history.set_last_played.call_count == 2, timeout=1000)
        assert history.set_last_played.call_args.args == ("C:/movies/film.mkv", None)
        assert date_edit.width() >= (
            date_edit.fontMetrics().horizontalAdvance("0000-00-00") + 30
        )
        assert view.side_content_widget.meta_widget.width() == date_edit.width()

    def test_play_history_load_does_not_block_the_gui_thread(self, qtbot):
        load_started = threading.Event()
        load_finished = threading.Event()

        def delayed_history(_path):
            load_started.set()
            time.sleep(0.15)
            load_finished.set()
            return PlayHistory(5, date(2024, 1, 2))

        history = MagicMock(spec=DbPlayHistory)
        history.get_history.side_effect = delayed_history
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            history,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        heartbeat: list[bool] = []
        timer = QTimer(view)
        timer.timeout.connect(lambda: heartbeat.append(True))
        timer.start(5)

        view.set_media_file_path("C:/movies/slow-film.mkv")

        assert load_started.wait(timeout=1)
        assert not load_finished.is_set()
        qtbot.waitUntil(load_finished.is_set, timeout=1000)
        assert heartbeat
        qtbot.waitUntil(
            lambda: view.side_content_widget.played_spin_box.value() == 5,
            timeout=1000,
        )
        assert view.side_content_widget.played_spin_box.value() == 5

    def test_play_history_save_does_not_block_the_gui_thread(self, qtbot):
        save_started = threading.Event()
        save_finished = threading.Event()

        def delayed_save(_path, _qty_played):
            save_started.set()
            time.sleep(0.15)
            save_finished.set()
            return True

        history = MagicMock(spec=DbPlayHistory)
        history.get_history.return_value = PlayHistory(3, date(2022, 8, 9))
        history.set_qty_played.side_effect = delayed_save
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            history,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/slow-save.mkv")
        played_spin_box = view.side_content_widget.played_spin_box
        qtbot.waitUntil(lambda: played_spin_box.value() == 3, timeout=1000)

        played_spin_box.setValue(4)

        assert save_started.wait(timeout=1)
        assert not save_finished.is_set()
        assert not played_spin_box.isEnabled()
        qtbot.waitUntil(save_finished.is_set, timeout=1000)
        qtbot.waitUntil(
            lambda: played_spin_box.isEnabled() and played_spin_box.value() == 4,
            timeout=1000,
        )

    def test_stale_play_history_load_cannot_replace_the_current_selection(self, qtbot):
        first_started = threading.Event()
        release_first = threading.Event()

        def delayed_history(path):
            if path.endswith("first.mkv"):
                first_started.set()
                release_first.wait(timeout=2)
                return PlayHistory(11, date(2021, 1, 1))
            return PlayHistory(22, date(2022, 2, 2))

        history = MagicMock(spec=DbPlayHistory)
        history.get_history.side_effect = delayed_history
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            history,
            lang=LangEn(),
        )
        qtbot.addWidget(view)

        view.set_media_file_path("C:/movies/first.mkv")
        assert first_started.wait(timeout=1)
        view.set_media_file_path("C:/movies/second.mkv")
        release_first.set()

        qtbot.waitUntil(
            lambda: view.side_content_widget.played_spin_box.value() == 22,
            timeout=1000,
        )
        assert view._current_play_history == PlayHistory(22, date(2022, 2, 2))

    @pytest.mark.parametrize("raises", [False, True])
    def test_failed_play_count_edit_should_restore_persisted_value(self, qtbot, raises):
        history = MagicMock(spec=DbPlayHistory)
        history.get_history.return_value = PlayHistory(3, date(2022, 8, 9))
        if raises:
            history.set_qty_played.side_effect = RuntimeError("write failed")
        else:
            history.set_qty_played.return_value = False
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            history,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/film.mkv")
        played_spin_box = view.side_content_widget.played_spin_box
        qtbot.waitUntil(lambda: played_spin_box.value() == 3, timeout=1000)

        played_spin_box.setValue(4)

        qtbot.waitUntil(lambda: played_spin_box.value() == 3, timeout=1000)
        status = view.side_content_widget.play_history_status_label
        qtbot.waitUntil(lambda: bool(status.text()), timeout=1000)
        assert not status.isHidden()

    def test_play_count_edit_should_allow_retry_after_save_failure(self, qtbot):
        history = MagicMock(spec=DbPlayHistory)
        history.get_history.return_value = PlayHistory(3, date(2022, 8, 9))
        history.set_qty_played.side_effect = [False, True]
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            history,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/film.mkv")
        played_spin_box = view.side_content_widget.played_spin_box
        status = view.side_content_widget.play_history_status_label
        qtbot.waitUntil(lambda: played_spin_box.value() == 3, timeout=1000)

        played_spin_box.setValue(4)
        qtbot.waitUntil(
            lambda: (
                played_spin_box.isEnabled()
                and played_spin_box.value() == 3
                and bool(status.text())
            ),
            timeout=1000,
        )

        played_spin_box.setValue(5)

        qtbot.waitUntil(
            lambda: (
                history.set_qty_played.call_count == 2
                and played_spin_box.isEnabled()
                and played_spin_box.value() == 5
                and not status.text()
            ),
            timeout=1000,
        )
        assert [call.args[1] for call in history.set_qty_played.call_args_list] == [
            4,
            5,
        ]

    @pytest.mark.parametrize("raises", [False, True])
    def test_failed_last_played_edit_should_restore_persisted_value(
        self, qtbot, raises
    ):
        history = MagicMock(spec=DbPlayHistory)
        history.get_history.return_value = PlayHistory(3, date(2022, 8, 9))
        if raises:
            history.set_last_played.side_effect = RuntimeError("write failed")
        else:
            history.set_last_played.return_value = False
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            history,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/film.mkv")
        date_edit = view.side_content_widget.last_played_date_edit
        status = view.side_content_widget.play_history_status_label
        qtbot.waitUntil(lambda: date_edit.date() == QDate(2022, 8, 9), timeout=1000)

        date_edit.setDate(QDate(2023, 1, 2))

        qtbot.waitUntil(
            lambda: date_edit.date() == QDate(2022, 8, 9) and bool(status.text()),
            timeout=1000,
        )

    def test_play_history_load_exception_should_disable_controls_and_report(
        self, qtbot
    ):
        history = MagicMock(spec=DbPlayHistory)
        history.get_history.side_effect = RuntimeError("read failed")
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            history,
            lang=LangEn(),
        )
        qtbot.addWidget(view)

        view.set_media_file_path("C:/movies/film.mkv")

        assert not view.side_content_widget.played_spin_box.isEnabled()
        qtbot.waitUntil(
            lambda: bool(view.side_content_widget.play_history_status_label.text()),
            timeout=1000,
        )

    def test_media_tags_load_add_and_save(self, qtbot, monkeypatch):
        class TagState(QObject):
            tags_changed = Signal()
            tag_counts_changed = Signal()

            def __init__(self):
                super().__init__()
                self.tags = [
                    {"tag": "Favorite", "color": "#808080"},
                    {"tag": "Comedy", "color": "#00ff00"},
                ]

            def add_tag(self, tag):
                self.tags.append({"tag": tag, "color": "#808080"})
                self.tags_changed.emit()

            def set_tags(self, tags):
                self.tags = tags
                self.tags_changed.emit()

        tag_state = TagState()
        tag_count_refreshes = []
        tag_state.tag_counts_changed.connect(lambda: tag_count_refreshes.append(True))
        tag_store = MagicMock()
        current_media_tags = ["Favorite"]
        tag_store.get_tags.side_effect = lambda _path: list(current_media_tags)

        def set_media_tags(_path, tags):
            current_media_tags[:] = tags
            return True

        tag_store.set_tags.side_effect = set_media_tags
        tag_store.list_tags.return_value = [
            {"tag": "Favorite", "color": "#808080"},
            {"tag": "Comedy", "color": "#00ff00"},
        ]
        tag_store.get_tag_counts.return_value = {"favorite": 2, "comedy": 1}

        def add_catalog_tag(tag, _color, *, publish_state):
            assert publish_state is False
            tag_state.tags.append({"tag": tag, "color": "#808080"})
            tag_store.list_tags.return_value = list(tag_state.tags)
            return True

        def set_tag_color(tag, color, *, publish_state):
            assert publish_state is False
            for item in tag_state.tags:
                if item["tag"].casefold() == tag.casefold():
                    item["color"] = color
            tag_store.list_tags.return_value = list(tag_state.tags)
            return True

        def update_catalog_tag(old_tag, new_tag, color, *, publish_state):
            assert publish_state is False
            for item in tag_state.tags:
                if item["tag"].casefold() == old_tag.casefold():
                    item.update(tag=new_tag, color=color)
            current_media_tags[:] = [
                new_tag if item.casefold() == old_tag.casefold() else item
                for item in current_media_tags
            ]
            tag_store.list_tags.return_value = list(tag_state.tags)
            return True

        tag_store.add_catalog_tag.side_effect = add_catalog_tag
        tag_store.set_tag_color.side_effect = set_tag_color
        tag_store.update_catalog_tag.side_effect = update_catalog_tag
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            tag_state=tag_state,
            lang=LangEn(),
        )
        qtbot.addWidget(view)

        view.set_media_file_path("C:/movies/film.mkv")
        tag_widget = view.side_content_widget.tag_cloud_widget
        qtbot.waitUntil(
            lambda: (
                tag_widget.tags == ["Favorite"] and tag_widget.add_button.isEnabled()
            ),
            timeout=1000,
        )
        assert tag_widget.tags == ["Favorite"]
        assert tag_widget.add_button.isEnabled()
        assert tag_widget.tags_layout.count() == 1
        assert not any(
            "Remove" in button.toolTip()
            for button in tag_widget.tags_container.findChildren(QToolButton)
        )

        tag_widget.add_button.click()
        popup = tag_widget._popup
        cloud = tag_widget._cloud
        assert popup is not None and popup.isVisible()
        assert popup.windowFlags() & Qt.WindowType.Popup
        assert cloud is not None
        assert cloud.filter_edit.placeholderText() == "Search tags"
        assert cloud.sort_combo.count() == 2
        assert [cloud.sort_combo.itemText(i) for i in range(2)] == ["A-Z", "0-9"]
        assert (
            tag_widget.header_layout.indexOf(tag_widget.title_label)
            < tag_widget.header_layout.indexOf(tag_widget.sort_combo)
            < tag_widget.header_layout.indexOf(tag_widget.add_button)
        )
        assert [tag["tag"] for tag in cloud.tags] == ["Comedy"]
        monkeypatch.setattr(
            "MyVideoExplorer.tag_cloud.tag_cloud_widget.QColorDialog.getColor",
            lambda *_args: QColor("#112233"),
        )
        color_button = cloud._tag_widgets[0][1].findChild(QToolButton, "edit_tag_color")
        assert color_button is not None
        assert not color_button.icon().isNull()
        assert "#00ff00" in color_button.styleSheet()
        color_button.click()
        qtbot.waitUntil(
            lambda: tag_widget._tag_colors.get("comedy") == "#112233",
            timeout=1000,
        )
        tag_store.set_tag_color.assert_any_call(
            "Comedy", "#112233", publish_state=False
        )
        tag_button = cloud._tag_widgets[0][1].findChild(QToolButton)
        assert tag_button is not None
        tag_button.click()
        qtbot.waitUntil(lambda: tag_widget.tags == ["Favorite", "Comedy"], timeout=1000)
        assert tag_store.set_tags.call_args.args == (
            "C:/movies/film.mkv",
            ["Favorite", "Comedy"],
        )
        assert len(tag_count_refreshes) == 1
        assert any(
            "Remove Comedy" in button.toolTip()
            for button in popup.findChildren(DelayedDeleteButton)
        )
        assigned_color_button = next(
            button
            for button in popup.findChildren(QToolButton)
            if button.toolTip() == "Change color for Comedy"
        )
        monkeypatch.setattr(
            "MyVideoExplorer.tag_cloud.tag_cloud_media.QColorDialog.getColor",
            lambda *_args: QColor("#334455"),
        )
        assigned_color_button.click()
        qtbot.waitUntil(
            lambda: tag_widget._tag_colors.get("comedy") == "#334455",
            timeout=1000,
        )
        tag_store.set_tag_color.assert_any_call(
            "Comedy", "#334455", publish_state=False
        )

        remove_button = next(
            button
            for button in popup.findChildren(DelayedDeleteButton)
            if "Remove Comedy" in button.toolTip()
        )
        assert not remove_button.icon().isNull()
        remove_button._unlock()
        remove_button.click()
        qtbot.waitUntil(lambda: tag_widget.tags == ["Favorite"], timeout=1000)
        assert tag_store.set_tags.call_args.args == (
            "C:/movies/film.mkv",
            ["Favorite"],
        )
        assert len(tag_count_refreshes) == 2
        assert not any(
            "Remove Comedy" in button.toolTip()
            for button in tag_widget.tags_container.findChildren(QToolButton)
        )
        tag_widget.add_button.click()
        assert any(tag["tag"] == "Comedy" for tag in cloud.tags)
        tag_button = cloud._tag_widgets[0][1].findChild(QToolButton)
        assert tag_button is not None
        tag_button.click()
        qtbot.waitUntil(lambda: tag_widget.tags == ["Favorite", "Comedy"], timeout=1000)
        tag_widget.add_button.click()
        assert tag_widget._new_tag_edit is not None
        tag_widget._new_tag_edit.setText("New")
        next(
            button
            for button in popup.findChildren(QPushButton)
            if button.text() == "Create and Add"
        ).click()
        qtbot.waitUntil(
            lambda: tag_widget.tags == ["Favorite", "Comedy", "New"], timeout=1000
        )

        assert tag_store.add_catalog_tag.call_args.args == ("New", "#808080")
        assert tag_store.add_catalog_tag.call_args.kwargs == {"publish_state": False}
        assert tag_store.set_tags.call_args.args == (
            "C:/movies/film.mkv",
            ["Favorite", "Comedy", "New"],
        )
        assert tag_widget.tags == ["Favorite", "Comedy", "New"]
        assert popup.windowFlags() & Qt.WindowType.Popup

        from MyVideoExplorer.tag_cloud.tag_cloud_widget import TagButton

        favorite_label = next(
            button
            for button in tag_widget.tags_container.findChildren(TagButton)
            if button.text() == "Favorite"
        )
        qtbot.mouseDClick(favorite_label, Qt.MouseButton.LeftButton)
        assert (
            tag_widget.tags_container.findChild(QToolButton, "save_assigned_tag_edit")
            is None
        )
        assert tag_widget.tags == current_media_tags

        tag_widget.add_button.click()
        popup_favorite = next(
            button
            for button in popup.findChildren(TagButton)
            if button.text() == "Favorite (2)"
        )
        qtbot.mouseDClick(popup_favorite, Qt.MouseButton.LeftButton)
        popup_name_edit = popup.findChild(QLineEdit, "edit_popup_assigned_tag_name")
        assert popup_name_edit is not None
        popup_name_edit.setText("Loved")
        popup_save = popup.findChild(QToolButton, "save_popup_assigned_tag")
        assert popup_save is not None
        popup_save.click()
        qtbot.waitUntil(
            lambda: tag_widget.tags == ["Loved", "Comedy", "New"], timeout=1000
        )
        assert tag_store.update_catalog_tag.call_args.args == (
            "Favorite",
            "Loved",
            "#808080",
        )
        assert tag_widget.tags == ["Loved", "Comedy", "New"]
        assert current_media_tags == tag_widget.tags
        tag_store.update_catalog_tag.assert_called_with(
            "Favorite", "Loved", "#808080", publish_state=False
        )

    def test_last_played_calendar_defaults_to_today_when_unset(self, qtbot):
        from MyVideoExplorer.media_info_side.media_info_side_content_widget import (
            LastPlayedDateEdit,
        )

        date_edit = LastPlayedDateEdit()
        date_edit.setMinimumDate(QDate(1900, 1, 1))
        date_edit.setDate(date_edit.minimumDate())
        qtbot.addWidget(date_edit)

        calendar = date_edit.calendarWidget()
        date_edit.eventFilter(calendar, QEvent(QEvent.Type.Show))
        QTest.qWait(10)

        assert calendar.selectedDate() == QDate.currentDate()
        assert date_edit.date() == date_edit.minimumDate()

        selected_date = QDate(2022, 8, 9)
        date_edit.setDate(selected_date)
        date_edit.eventFilter(calendar, QEvent(QEvent.Type.Show))
        QTest.qWait(10)
        assert calendar.selectedDate() == selected_date

    def test_tag_button_requires_an_indexed_media_record(self, qtbot):
        tag_store = MagicMock()
        tag_store.get_tags.return_value = None
        tag_store.list_tags.return_value = []
        tag_store.get_tag_counts.return_value = {}

        tag_state = MagicMock()
        tag_state.tags = []

        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            tag_state=tag_state,
            lang=LangEn(),
        )
        qtbot.addWidget(view)

        tag_widget = view.side_content_widget.tag_cloud_widget
        assert not tag_widget.add_button.isEnabled()

        # A missing row is different from an indexed row with no assigned tags.
        view.set_media_file_path("C:/movies/untagged.mkv")
        qtbot.waitUntil(lambda: tag_store.get_tags.call_count == 1, timeout=1000)
        assert not tag_widget.add_button.isEnabled()

        tag_store.get_tags.return_value = []
        view.set_media_file_path("C:/movies/indexed-untagged.mkv")
        qtbot.waitUntil(lambda: tag_widget.add_button.isEnabled(), timeout=1000)

        # When selection is cleared
        view.set_media_file_path(None)
        assert not tag_widget.add_button.isEnabled()

    def test_tag_load_exception_should_disable_editing_and_report(self, qtbot):
        tag_store = MagicMock()
        tag_store.get_tags.side_effect = RuntimeError("read failed")
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            lang=LangEn(),
        )
        qtbot.addWidget(view)

        view.set_media_file_path("C:/movies/film.mkv")

        tag_widget = view.side_content_widget.tag_cloud_widget
        qtbot.waitUntil(
            lambda: bool(view.side_content_widget.tag_status_label.text()),
            timeout=1000,
        )
        assert not tag_widget.add_button.isEnabled()
        assert view.side_content_widget.tag_status_label.text()

    @pytest.mark.parametrize("raises", [False, True])
    def test_failed_tag_add_should_keep_tags_and_report(self, qtbot, raises):
        tag_store = MagicMock()
        tag_store.get_tags.return_value = ["Favorite"]
        tag_store.list_tags.return_value = [
            {"tag": "Favorite", "color": "#808080"},
            {"tag": "Comedy", "color": "#00ff00"},
        ]
        tag_store.get_tag_counts.return_value = {}
        if raises:
            tag_store.set_tags.side_effect = RuntimeError("write failed")
        else:
            tag_store.set_tags.return_value = False
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/film.mkv")
        qtbot.waitUntil(
            lambda: view.side_content_widget.tag_cloud_widget.tags == ["Favorite"],
            timeout=1000,
        )

        view.side_content_widget.tag_cloud_widget.tag_added.emit("Comedy")

        qtbot.waitUntil(
            lambda: bool(view.side_content_widget.tag_status_label.text()),
            timeout=1000,
        )
        assert view.side_content_widget.tag_cloud_widget.tags == ["Favorite"]
        assert view.side_content_widget.tag_status_label.text()

    def test_failed_picker_assignment_should_keep_dialog_open_and_report(self, qtbot):
        tag_store = MagicMock()
        tag_store.get_tags.return_value = ["Favorite"]
        tag_store.list_tags.return_value = [
            {"tag": "Favorite", "color": "#808080"},
            {"tag": "Comedy", "color": "#00ff00"},
        ]
        tag_store.get_tag_counts.return_value = {"comedy": 2}
        tag_store.set_tags.side_effect = [False, True]
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/film.mkv")
        qtbot.waitUntil(
            lambda: view.side_content_widget.tag_cloud_widget.tags == ["Favorite"],
            timeout=1000,
        )
        tag_widget = view.side_content_widget.tag_cloud_widget
        tag_widget._show_tag_cloud()
        popup = tag_widget._popup
        assert popup is not None and popup.isVisible()

        comedy_chip = next(
            chip for tag, chip in popup.cloud._tag_widgets if tag["tag"] == "Comedy"
        )
        comedy_button = comedy_chip.findChild(QToolButton)
        assert comedy_button is not None
        comedy_button.click()

        qtbot.waitUntil(lambda: bool(popup.operation_status_label.text()), timeout=1000)
        assert tag_widget.tags == ["Favorite"]
        assert popup.isVisible()
        assert popup.operation_status_label.isVisible()
        assert view.side_content_widget.tag_status_label.text()

        comedy_button.click()

        qtbot.waitUntil(lambda: tag_widget.tags == ["Favorite", "Comedy"], timeout=1000)
        assert tag_widget.tags == ["Favorite", "Comedy"]
        assert not popup.isVisible()

    def test_media_selection_should_reuse_catalog_and_count_snapshots(self, qtbot):
        tag_store = MagicMock()
        tag_store.get_tags.return_value = ["Favorite"]
        tag_store.list_tags.return_value = [
            {"tag": "Favorite", "color": "#808080"},
            {"tag": "Comedy", "color": "#00ff00"},
        ]
        tag_store.get_tag_counts.return_value = {"favorite": 1}
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        tag_store.list_tags.reset_mock()
        tag_store.get_tag_counts.reset_mock()

        view.set_media_file_path("C:/movies/film.mkv")

        tag_store.list_tags.assert_not_called()
        tag_store.get_tag_counts.assert_not_called()

    def test_failed_tag_remove_should_keep_tags_and_report(self, qtbot):
        tag_store = MagicMock()
        tag_store.get_tags.return_value = ["Favorite", "Comedy"]
        tag_store.list_tags.return_value = []
        tag_store.get_tag_counts.return_value = {}
        tag_store.set_tags.return_value = False
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/film.mkv")
        qtbot.waitUntil(
            lambda: (
                view.side_content_widget.tag_cloud_widget.tags == ["Favorite", "Comedy"]
            ),
            timeout=1000,
        )

        view._remove_media_tag("Comedy")

        qtbot.waitUntil(
            lambda: bool(view.side_content_widget.tag_status_label.text()),
            timeout=1000,
        )

        assert view.side_content_widget.tag_cloud_widget.tags == [
            "Favorite",
            "Comedy",
        ]
        assert view.side_content_widget.tag_status_label.text()

    def test_selection_change_should_close_tag_picker_and_clear_stale_tags(self, qtbot):
        tag_store = MagicMock()
        tag_store.get_tags.return_value = ["Favorite"]
        tag_store.list_tags.return_value = []
        tag_store.get_tag_counts.return_value = {}
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/indexed.mkv")
        qtbot.waitUntil(
            lambda: view.side_content_widget.tag_cloud_widget.tags == ["Favorite"],
            timeout=1000,
        )
        tag_widget = view.side_content_widget.tag_cloud_widget
        tag_widget._show_tag_cloud()
        assert tag_widget._popup is not None and tag_widget._popup.isVisible()

        tag_store.get_tags.return_value = None
        view.set_media_file_path("C:/movies/unindexed.mkv")
        qtbot.waitUntil(lambda: not tag_widget.add_button.isEnabled(), timeout=1000)

        assert tag_widget._popup is not None and not tag_widget._popup.isVisible()
        assert tag_widget.tags == []
        assert not tag_widget.add_button.isEnabled()

    def test_missing_tag_record_after_refresh_should_clear_tags_and_disable(
        self, qtbot
    ):
        tag_store = MagicMock()
        tag_store.get_tags.return_value = ["Favorite"]
        tag_store.list_tags.return_value = []
        tag_store.get_tag_counts.return_value = {}
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            tag_store=tag_store,
            lang=LangEn(),
        )
        qtbot.addWidget(view)
        view.set_media_file_path("C:/movies/film.mkv")
        qtbot.waitUntil(
            lambda: view.side_content_widget.tag_cloud_widget.tags == ["Favorite"],
            timeout=1000,
        )
        assert view.side_content_widget.tag_cloud_widget.tags == ["Favorite"]

        tag_store.get_tags.return_value = None
        view._refresh_current_media_tags()

        qtbot.waitUntil(
            lambda: not view.side_content_widget.tag_cloud_widget.tags, timeout=1000
        )
        assert view.side_content_widget.tag_cloud_widget.tags == []
        assert not view.side_content_widget.tag_cloud_widget.add_button.isEnabled()

    def test_language_catalog_should_reach_header_date_and_facts(self, qtbot):
        lang = LangEn()
        side_strings = lang.ui.media_info_side
        side_strings.nfo_title = "Details column"
        side_strings.collapse_nfo = "Hide details column"
        side_strings.clear_date = "Remove date"
        side_strings.clear_date_tooltip = "Custom date guidance"
        side_strings.score = "Custom score"
        side_strings.mpaa = "Custom rating"
        side_strings.runtime = "Custom duration"
        side_strings.genres = "Custom categories"
        view = MediaInfoSideView(
            MagicMock(spec=NfoParseUtil),
            MagicMock(spec=StrUtil),
            MagicMock(),
            lang=lang,
        )
        qtbot.addWidget(view)

        content = view.side_content_widget
        assert content.header_widget.title_label.text() == "Details column"
        assert content.header_widget.collapse_button.toolTip() == (
            "Hide details column"
        )
        assert content.header_widget.collapse_button.accessibleName() == (
            "Hide details column"
        )
        assert content.last_played_date_edit.toolTip() == "Custom date guidance"
        assert (
            content.facts_widget.fixed_field_widgets_by_key["rating"].label_name.text()
            == "Custom score"
        )
        assert (
            content.facts_widget.fixed_field_widgets_by_key["mpaa"].label_name.text()
            == "Custom rating"
        )
        assert (
            content.facts_widget.fixed_field_widgets_by_key["runtime"].label_name.text()
            == "Custom duration"
        )
        assert (
            content.facts_widget.fixed_field_widgets_by_key["genres"].label_name.text()
            == "Custom categories"
        )

        context_menu = content.last_played_date_edit._build_context_menu()
        assert [action.text() for action in context_menu.actions()] == ["Remove date"]
        context_menu.deleteLater()
