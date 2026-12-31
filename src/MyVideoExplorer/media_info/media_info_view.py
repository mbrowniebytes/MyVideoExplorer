from __future__ import annotations

from copy import deepcopy

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info_scroll_content_widget import (
    MediaInfoScrollContentWidget,
)
from MyVideoExplorer.media_info.media_info_toolbar_widget import MediaInfoToolbarWidget
from MyVideoExplorer.media_info_section.media_info_section_actors import (
    MediaInfoActorsSection,
)
from MyVideoExplorer.media_info_section.media_info_section_common import (
    MediaInfoCommonSection,
)
from MyVideoExplorer.media_info_section.media_info_section_definitions import (
    MEDIA_INFO_SECTION_ACTORS,
    MEDIA_INFO_SECTION_AUDIOS,
    MEDIA_INFO_SECTION_COMMON,
    MEDIA_INFO_SECTION_IDS,
    MEDIA_INFO_SECTION_PLOT,
    MEDIA_INFO_SECTION_SUBTITLES,
    MEDIA_INFO_SECTION_VIDEOS,
    MEDIA_INFO_SECTIONS_HIDDEN_IN_IMAGE_LIST,
    MEDIA_INFO_VIEW_MODE_DEFAULT,
    MEDIA_INFO_VIEW_MODE_IMAGE_LIST,
)
from MyVideoExplorer.media_info_section.media_info_section_details import (
    MediaInfoDetailsSection,
)
from MyVideoExplorer.media_info_section.media_info_section_plot import (
    MediaInfoPlotSection,
)
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class MediaInfoView(QWidget, ThemableMixin):
    info_play_video_btn_clicked = Signal(object)

    def __init__(
        self,
        nfo_parse_util: NfoParseUtil,
        str_util: StrUtil,
        log_util: LogUtil,
        lang: LangEn,
    ) -> None:
        super().__init__()
        self.log_util = log_util
        self.lang = lang
        self._ui_utils = UIUtils()

        self.nfo_parse_util = nfo_parse_util
        self.str_util = str_util

        self.movie_info: dict | None = None
        self.view_mode = MEDIA_INFO_VIEW_MODE_DEFAULT
        self._pending_movie_info: dict | None = None
        self._section_build_timer = QTimer(self)
        self._section_build_timer.setSingleShot(True)
        self._section_build_timer.timeout.connect(self._build_pending_sections)

        # Create child widgets with this view as parent to avoid top-level windows
        self.toolbar_widget = MediaInfoToolbarWidget(self.lang, parent=self)
        self.scroll_content_widget = MediaInfoScrollContentWidget(
            log_util, self.lang, parent=self
        )

        self.common_section = MediaInfoCommonSection(
            self.str_util, self.lang, parent=self
        )
        self.plot_section = MediaInfoPlotSection(self.lang, parent=self)
        self.ids_section = MediaInfoDetailsSection(self.lang, parent=self)
        self.videos_section = MediaInfoDetailsSection(self.lang, parent=self)
        self.audios_section = MediaInfoDetailsSection(self.lang, parent=self)
        self.subtitles_section = MediaInfoDetailsSection(self.lang, parent=self)
        self.actors_section = MediaInfoActorsSection(self.lang, parent=self)
        self._section_visibility_by_id = {
            MEDIA_INFO_SECTION_COMMON: True,
            MEDIA_INFO_SECTION_PLOT: True,
            MEDIA_INFO_SECTION_IDS: True,
            MEDIA_INFO_SECTION_VIDEOS: True,
            MEDIA_INFO_SECTION_AUDIOS: True,
            MEDIA_INFO_SECTION_SUBTITLES: True,
            MEDIA_INFO_SECTION_ACTORS: True,
        }

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.addWidget(self.toolbar_widget)
        self.main_layout.addWidget(self.scroll_content_widget)

        self.toolbar_widget.section_visibility_toggle_requested.connect(
            lambda p: self._toggle_section(p.data)
        )
        self.toolbar_widget.play_video_requested.connect(self.play_video)

        # Backward-compatible aliases for existing tests/callers.
        self.section_widgets = self.scroll_content_widget.section_widgets_by_id
        self.toggle_layout = self.toolbar_widget.toolbar_layout
        self.content_container = self.scroll_content_widget.content_container_widget
        self.media_info_layout = self.scroll_content_widget.section_layout
        self.scroll_area = self.scroll_content_widget.scroll_area

        self.clear_nfo()

    def refresh(self, folder_path: str) -> None:
        parsed_movie_info = self.nfo_parse_util.parse_nfo(folder_path=folder_path)
        self.set_movie_info(parsed_movie_info)

    def set_movie_info(self, movie_info: dict | None) -> None:
        movie_info_snapshot = deepcopy(movie_info) if movie_info else None
        if self.movie_info == movie_info_snapshot and self._pending_movie_info is None:
            return

        self.movie_info = movie_info_snapshot
        self._reset_section_visibility_preferences()
        if not movie_info_snapshot:
            self.clear_nfo()
            return

        self._schedule_section_build(movie_info_snapshot)

    def build(self, folder_path: str) -> None:
        self.setStyleSheet(APP_THEME.container_qss())
        parsed_movie_info = self.nfo_parse_util.parse_nfo(folder_path=folder_path)
        self.set_movie_info(parsed_movie_info)

        self.apply_theme()

    def clear_nfo(self) -> None:
        self._section_build_timer.stop()
        self._pending_movie_info = None
        self.movie_info = None
        self._reset_section_visibility_preferences()
        self.scroll_content_widget.clear_for_empty_nfo()
        self.toolbar_widget.rebuild_for_view_mode(self.view_mode)
        self._sync_toolbar_section_visibility()

    def build_from_movie_info(self, movie_info: dict | None) -> None:
        self.set_movie_info(movie_info)

    def _schedule_section_build(self, movie_info: dict) -> None:
        self._section_build_timer.stop()
        self.toolbar_widget.rebuild_for_view_mode(self.view_mode)
        self._pending_movie_info = deepcopy(movie_info)
        self._sync_toolbar_section_visibility()
        self._section_build_timer.start(150)

    def _build_pending_sections(self) -> None:
        movie_info = self._pending_movie_info
        self._pending_movie_info = None
        if movie_info is not None:
            self._build_or_update_sections(movie_info)

    def set_view_mode(self, mode: str) -> None:
        if self.view_mode == mode:
            return

        self.view_mode = mode
        self.toolbar_widget.rebuild_for_view_mode(self.view_mode)

        if self.movie_info:
            self._schedule_section_build(self.movie_info)
        else:
            self._sync_toolbar_section_visibility()

    def play_video(self, payload: SignalPayload | None = None) -> None:
        self.info_play_video_btn_clicked.emit(
            payload
            or SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Play Video Requested",
                description="Emitted when play video button is clicked in view.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        self.common_section.apply_theme()
        self.plot_section.apply_theme()
        self.ids_section.apply_theme()
        self.videos_section.apply_theme()
        self.audios_section.apply_theme()
        self.subtitles_section.apply_theme()
        self.actors_section.apply_theme()

    def _build_or_update_sections(self, movie_info: dict) -> None:
        self._build_common_section(movie_info)
        self._build_ids_section(movie_info)
        self._build_plot_section(movie_info)
        self._build_media_stream_sections(movie_info)
        self._build_actors_section(movie_info)

        self.scroll_content_widget.order_sections()
        self._sync_toolbar_section_visibility()

    def _build_common_section(self, movie_info: dict) -> None:
        self.common_section.build(movie_info, self.view_mode)
        self._add_section(MEDIA_INFO_SECTION_COMMON, self.common_section)
        self.common_section.apply_theme()

    def _build_ids_section(self, movie_info: dict) -> None:
        self.ids_section.build_ids(movie_info.get("ids", []))
        self._add_section(MEDIA_INFO_SECTION_IDS, self.ids_section)
        self.ids_section.apply_theme()

    def _build_plot_section(self, movie_info: dict) -> None:
        self.plot_section.build(movie_info.get("plot", ""))
        self._add_section(MEDIA_INFO_SECTION_PLOT, self.plot_section)
        self.plot_section.apply_theme()

    def _build_media_stream_sections(self, movie_info: dict) -> None:
        if self.view_mode == MEDIA_INFO_VIEW_MODE_IMAGE_LIST:
            self._remove_sections_hidden_in_image_list()
            return

        self.videos_section.build_videos(movie_info.get("videos", []))
        self._add_section(MEDIA_INFO_SECTION_VIDEOS, self.videos_section)
        self.videos_section.apply_theme()

        self.audios_section.build_audios(movie_info.get("audios", []))
        self._add_section(MEDIA_INFO_SECTION_AUDIOS, self.audios_section)
        self.audios_section.apply_theme()

        self.subtitles_section.build_subtitles(movie_info.get("subtitles", []))
        self._add_section(MEDIA_INFO_SECTION_SUBTITLES, self.subtitles_section)
        self.subtitles_section.apply_theme()

    def _remove_sections_hidden_in_image_list(self) -> None:
        for section_id in MEDIA_INFO_SECTIONS_HIDDEN_IN_IMAGE_LIST:
            self.scroll_content_widget.remove_section_if_present(section_id)

    def _build_actors_section(self, movie_info: dict) -> None:
        self.actors_section.build(movie_info.get("actors", []))
        self._add_section(MEDIA_INFO_SECTION_ACTORS, self.actors_section)
        self.actors_section.apply_theme()

    def _toggle_section(self, section_id: str) -> None:
        is_section_visible = self.scroll_content_widget.toggle_section_visibility(
            section_id
        )

        if is_section_visible is not None:
            self._section_visibility_by_id[section_id] = is_section_visible
            self.toolbar_widget.set_section_toggle_checked(
                section_id, is_section_visible
            )
        else:
            self._sync_toolbar_section_visibility()

    def _add_section(self, section_id: str, section_widget: QWidget) -> None:
        self.scroll_content_widget.add_section_if_missing(section_id, section_widget)
        section_widget.setVisible(self._section_visibility_by_id[section_id])

    def _sync_toolbar_section_visibility(self) -> None:
        for (
            section_id,
            toggle_button,
        ) in self.toolbar_widget.section_toggle_buttons_by_id.items():
            toggle_button.setChecked(self._section_visibility_by_id[section_id])

    def _reset_section_visibility_preferences(self) -> None:
        for section_id in self._section_visibility_by_id:
            self._section_visibility_by_id[section_id] = True
