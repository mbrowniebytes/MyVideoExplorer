from __future__ import annotations

from copy import deepcopy
from datetime import date

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.models.play_history import PlayHistory
from MyVideoExplorer.db.models.tag_state_protocol import TagStateProtocol
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info_section.media_info_section_definitions import (
    MEDIA_INFO_VIEW_MODE_IMAGE_LIST,
)
from MyVideoExplorer.media_info_section.media_info_section_plot import (
    MediaInfoPlotSection,
)
from MyVideoExplorer.media_info_side.media_info_side_content_widget import (
    MediaInfoSideContentWidget,
)
from MyVideoExplorer.media_info_side.media_info_side_controller import (
    MediaInfoSideController,
)
from MyVideoExplorer.media_info_side.media_info_side_operation import (
    MediaInfoSideOperation,
)
from MyVideoExplorer.media_info_side.media_info_side_request import (
    MediaInfoSideRequest,
)
from MyVideoExplorer.media_info_side.media_info_side_result import (
    MediaInfoSideResult,
)
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class MediaInfoSideView(QWidget, ThemableMixin):
    """
    Side view displaying metadata and quick actions for a media item.
    """

    info_side_play_video_btn_clicked = Signal(object)
    tag_clicked = Signal(str)

    def __init__(
        self,
        nfo_parse_util: NfoParseUtil,
        str_util: StrUtil,
        log_util,
        play_history: DbPlayHistory | None = None,
        tag_store: DbTags | None = None,
        tag_state: TagStateProtocol | None = None,
        settings_state: SettingsState | None = None,
        lang: LangEn | None = None,
    ) -> None:
        super().__init__()
        self.log_util = log_util
        self.lang = lang or LangEn()
        self._ui_utils = UIUtils()

        self.nfo_parse_util = nfo_parse_util
        self.str_util = str_util
        self.play_history = play_history
        self.tag_store = tag_store
        self.tag_state = tag_state
        self.settings_state = settings_state
        self.media_file_path = ""
        self._media_state_generation = 0
        self.media_state_controller = MediaInfoSideController(
            play_history, tag_store, self
        )
        self.media_state_controller.result_ready.connect(self._on_media_state_result)

        self.current_movie_info: dict | None = None
        self._movie_info_initialized = False
        self.current_view_mode = MEDIA_INFO_VIEW_MODE_IMAGE_LIST
        self._current_play_history: PlayHistory | None = None
        self._media_tags_editable = False

        # Make child widgets owned by this view to avoid creating top-level windows
        self.side_content_widget = MediaInfoSideContentWidget(
            self.str_util,
            parent=self,
            tag_state=tag_state,
            tag_store=tag_store,
            settings_state=settings_state,
            lang=self.lang,
        )
        self.side_content_widget.hide()
        self.side_content_widget.column_widths_changed.connect(self.setFixedWidth)
        self.side_content_widget.tag_cloud_widget.tag_clicked.connect(self.tag_clicked)

        self.plot_section = MediaInfoPlotSection(self.lang)
        self.empty_nfo_placeholder_widget = QLabel(
            self.lang.ui.media_info.empty_nfo, self
        )
        self.empty_nfo_placeholder_widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_nfo_placeholder_widget.setStyleSheet(APP_THEME.secondary_label_qss())

        self.media_info_side_layout = self._ui_utils.apply_compact_layout(
            self, QVBoxLayout
        )
        self.media_info_side_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.media_info_side_layout.setContentsMargins(0, 10, 0, 5)

        self.media_info_side_layout.addWidget(self.side_content_widget)
        self.media_info_side_layout.addWidget(self.empty_nfo_placeholder_widget)

        self.setMinimumWidth(200)
        self.setMaximumWidth(400)
        self.side_content_widget.played_count_changed.connect(self._save_played_count)
        self.side_content_widget.last_played_changed.connect(self._save_last_played)
        self.side_content_widget.tag_cloud_widget.tag_added.connect(self._add_media_tag)
        self.side_content_widget.tag_cloud_widget.tag_removed.connect(
            self._remove_media_tag
        )
        if self.tag_state is not None:
            self.tag_state.tags_changed.connect(self._refresh_current_media_tags)

        # Backward-compatible aliases for existing tests/callers.
        self.movie_info = self.current_movie_info
        self.view_mode = self.current_view_mode

    def refresh(self, folder_path: str) -> None:
        """Parse and display NFO information for the given folder."""
        parsed_movie_info = self.nfo_parse_util.parse_nfo(folder_path=folder_path)
        self.set_movie_info(parsed_movie_info)

    def set_movie_info(self, movie_info: dict | None) -> None:
        """Set movie info and update the side view if the data changed."""
        movie_info_snapshot = deepcopy(movie_info) if movie_info else None
        if (
            self._movie_info_initialized
            and self.current_movie_info == movie_info_snapshot
        ):
            return

        self.current_movie_info = movie_info_snapshot
        self._movie_info_initialized = True

        # Backward-compatible alias.
        self.movie_info = self.current_movie_info

        self._render_movie_info(movie_info_snapshot)

    def build(self, folder_path: str) -> None:
        """Build the side view for a given folder path."""
        self.apply_theme()
        self.refresh(folder_path)

    def clear_nfo(self) -> None:
        """Clear NFO details while keeping the play-history metadata visible."""
        self.set_movie_info(None)

    def _clear_nfo_presentation(self) -> None:
        self.side_content_widget.set_nfo_available(False)
        self.plot_section.build("")
        self._sync_side_content_visibility()

    def build_nfo(self, movie_info: dict | None) -> None:
        """Backward-compatible wrapper for updating from a movie info dictionary."""
        self.set_movie_info(movie_info)

    def get_plot_section(self) -> MediaInfoPlotSection:
        """Return the plot section widget."""
        return self.plot_section

    def set_plot_text(self, movie_info: dict | None) -> None:
        """Update the cached plot section from movie info data."""
        self.set_movie_info(movie_info)

    def build_from_movie_info(self, movie_info: dict | None) -> None:
        """Build or update side view widgets from movie info data."""
        self.set_movie_info(movie_info)

    def _render_movie_info(self, movie_info: dict | None) -> None:
        if not movie_info:
            self._clear_nfo_presentation()
            return

        self.side_content_widget.set_nfo_available(True)
        self.side_content_widget.update_from_movie_info(movie_info)
        self.plot_section.build(movie_info.get("plot", ""))
        self._sync_side_content_visibility()

    def set_media_file_path(self, file_path: str | None) -> None:
        """Load play history for the currently selected video's indexed record."""
        selected_path = file_path or ""
        tag_widget = self.side_content_widget.tag_cloud_widget
        path_changed = selected_path != self.media_file_path
        if path_changed:
            self._media_tags_editable = False
            self._display_play_history(None)
            tag_widget.set_enabled(False)
            tag_widget.set_tags(None)
        self.media_file_path = selected_path
        self.side_content_widget.set_meta_available(bool(self.media_file_path))
        self._sync_side_content_visibility()
        self.side_content_widget.set_play_history_status("")
        self.side_content_widget.set_tag_status("")
        self._media_state_generation += 1
        if not self.media_file_path:
            self._display_play_history(None)
            self._media_tags_editable = False
            tag_widget.set_tags(None)
            tag_widget.set_enabled(False)
            return

        self._set_history_controls_enabled(False)
        if path_changed:
            tag_widget.set_enabled(False)
        else:
            tag_widget.set_update_pending(True)
        self.media_state_controller.submit(
            MediaInfoSideRequest(
                operation=MediaInfoSideOperation.LOAD,
                generation=self._media_state_generation,
                file_path=self.media_file_path,
            )
        )

    def refresh_play_history(self) -> None:
        """Reload the displayed history after playback updates the database."""
        self.set_media_file_path(self.media_file_path)

    def _refresh_current_media_tags(self) -> None:
        if not self.media_file_path:
            return
        self._media_state_generation += 1
        self.media_state_controller.submit(
            MediaInfoSideRequest(
                operation=MediaInfoSideOperation.LOAD,
                generation=self._media_state_generation,
                file_path=self.media_file_path,
            )
        )

    def set_view_mode(self, mode: str) -> None:
        """Set the current view mode."""
        self.current_view_mode = mode

        # Backward-compatible alias.
        self.view_mode = self.current_view_mode

    def play_video(self, payload: SignalPayload | None = None) -> None:
        """Emit the side-view play-video signal."""
        self.info_side_play_video_btn_clicked.emit(
            payload
            or SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Play Video Requested",
                description="Emitted when play video button is clicked in side view.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def apply_theme(self) -> None:
        """Apply theme to this view and child widgets."""
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        self.plot_section.apply_theme()

    def _sync_side_content_visibility(self) -> None:
        has_content = bool(self.media_file_path) or self.current_movie_info is not None
        self.side_content_widget.setVisible(has_content)
        self.empty_nfo_placeholder_widget.setVisible(self.current_movie_info is None)

    def _display_play_history(self, history: PlayHistory | None) -> None:
        self._current_play_history = history
        controls = (
            self.side_content_widget.played_spin_box,
            self.side_content_widget.last_played_date_edit,
        )
        for control in controls:
            control.blockSignals(True)

        if history is None:
            self.side_content_widget.played_spin_box.setValue(0)
            self.side_content_widget.last_played_date_edit.setDate(
                self.side_content_widget.last_played_date_edit.minimumDate()
            )
        else:
            self.side_content_widget.played_spin_box.setValue(history.qty_played)
            played_date = history.last_played
            self.side_content_widget.last_played_date_edit.setDate(
                QDate.fromString(played_date.isoformat(), "yyyy-MM-dd")
                if played_date
                else self.side_content_widget.last_played_date_edit.minimumDate()
            )

        for control in controls:
            control.blockSignals(False)
            control.setEnabled(history is not None and self.play_history is not None)

    def _save_played_count(self, qty_played: int) -> None:
        if not self.play_history or not self.media_file_path:
            return
        self._set_history_controls_enabled(False)
        self.media_state_controller.submit(
            MediaInfoSideRequest(
                operation=MediaInfoSideOperation.SAVE_PLAY_COUNT,
                generation=self._media_state_generation,
                file_path=self.media_file_path,
                qty_played=qty_played,
                previous_history=self._current_play_history,
            )
        )

    def _save_last_played(self, played_date: QDate) -> None:
        if not self.play_history or not self.media_file_path:
            return
        last_played: date | None = (
            None
            if played_date
            == self.side_content_widget.last_played_date_edit.minimumDate()
            else date.fromisoformat(played_date.toString("yyyy-MM-dd"))
        )
        self._set_history_controls_enabled(False)
        self.media_state_controller.submit(
            MediaInfoSideRequest(
                operation=MediaInfoSideOperation.SAVE_LAST_PLAYED,
                generation=self._media_state_generation,
                file_path=self.media_file_path,
                last_played=last_played,
                previous_history=self._current_play_history,
            )
        )

    def _set_history_controls_enabled(self, enabled: bool) -> None:
        controls = (
            self.side_content_widget.played_spin_box,
            self.side_content_widget.last_played_date_edit,
        )
        can_edit = enabled and self.play_history is not None
        for control in controls:
            control.setEnabled(can_edit and self._current_play_history is not None)

    def _on_media_state_result(self, result: MediaInfoSideResult) -> None:
        request = result.request
        operation = request.operation
        if (
            operation is MediaInfoSideOperation.SAVE_TAGS
            and result.saved
            and self.tag_state is not None
        ):
            self.tag_state.tag_counts_changed.emit()

        if request.generation != self._media_state_generation or (
            request.file_path != self.media_file_path
        ):
            return

        if operation is MediaInfoSideOperation.LOAD:
            self._apply_loaded_media_state(result)
        elif operation in (
            MediaInfoSideOperation.SAVE_PLAY_COUNT,
            MediaInfoSideOperation.SAVE_LAST_PLAYED,
        ):
            self._apply_play_history_save_result(result)
        else:
            self._apply_media_tags_save_result(result)

    def _apply_loaded_media_state(self, result: MediaInfoSideResult) -> None:
        if result.history_error or result.error:
            self.log_util.error(
                f"Could not load play history for {result.request.file_path}: "
                f"{result.history_error or result.error}"
            )
            self._display_play_history(None)
            self.side_content_widget.set_play_history_status(
                self.lang.ui.media_info_side.play_history_load_failed
            )
        else:
            self._display_play_history(result.history)
            self.side_content_widget.set_play_history_status("")

        tag_widget = self.side_content_widget.tag_cloud_widget
        tag_widget.set_update_pending(False)
        if self.tag_store is None:
            self._media_tags_editable = False
            tag_widget.set_tags(None)
            tag_widget.set_enabled(False)
            self.side_content_widget.set_tag_status("")
        elif result.tags_error or result.error:
            self.log_util.error(
                f"Could not load tags for {result.request.file_path}: "
                f"{result.tags_error or result.error}"
            )
            self._media_tags_editable = False
            tag_widget.set_enabled(False)
            self.side_content_widget.set_tag_status(
                self.lang.ui.media_info_side.tags_load_failed
            )
        elif result.tags is None:
            self._media_tags_editable = False
            tag_widget.set_tags(None)
            tag_widget.set_enabled(False)
            self.side_content_widget.set_tag_status(
                self.lang.ui.media_info_side.tags_unavailable
            )
        else:
            self._media_tags_editable = True
            tag_widget.set_tags(list(result.tags))
            tag_widget.set_enabled(True)
            self.side_content_widget.set_tag_status("")

    def _apply_play_history_save_result(self, result: MediaInfoSideResult) -> None:
        request = result.request
        if result.saved:
            self._display_play_history(result.history)
            self.side_content_widget.set_play_history_status("")
            return

        if result.error:
            self.log_util.error(
                f"Could not save play history for {request.file_path}: {result.error}"
            )
        else:
            self.log_util.warning(
                f"Could not save play history for {request.file_path}"
            )
        if result.history_error:
            self.log_util.error(
                f"Could not reload play history for {request.file_path}: "
                f"{result.history_error}"
            )
        self._display_play_history(result.history)
        self.side_content_widget.set_play_history_status(
            self.lang.ui.media_info_side.play_history_save_failed
        )

    def _apply_media_tags_save_result(self, result: MediaInfoSideResult) -> None:
        tag_widget = self.side_content_widget.tag_cloud_widget
        if not result.saved:
            if result.error:
                self.log_util.error(
                    f"Could not save tags for {result.request.file_path}: "
                    f"{result.error}"
                )
            else:
                self.log_util.warning(
                    f"Could not save tags for {result.request.file_path}"
                )
            self.side_content_widget.set_tag_status(
                self.lang.ui.media_info_side.tags_save_failed
            )
        else:
            self.side_content_widget.set_tag_status("")

        self._media_tags_editable = True
        tag_widget.set_tags(list(result.tags or ()))
        tag_widget.set_update_pending(False)
        if result.request.assignment_tag is not None:
            tag_widget.resolve_media_tag_assignment(
                result.request.assignment_tag,
                saved=bool(result.saved),
                error=result.error or self.lang.ui.tag_cloud.tag_assignment_save_error,
            )

    def _save_media_tags(
        self, updated_tags: list[str], *, assignment_tag: str | None = None
    ) -> None:
        if (
            not self.tag_store
            or not self.media_file_path
            or not self._media_tags_editable
        ):
            return
        tag_widget = self.side_content_widget.tag_cloud_widget
        previous_tags = tuple(tag_widget.tags)
        self._media_tags_editable = False
        if assignment_tag is not None:
            tag_widget.mark_assignment_pending(assignment_tag)
        else:
            tag_widget.set_update_pending(True)
        self.media_state_controller.submit(
            MediaInfoSideRequest(
                operation=MediaInfoSideOperation.SAVE_TAGS,
                generation=self._media_state_generation,
                file_path=self.media_file_path,
                tags=tuple(updated_tags),
                previous_tags=previous_tags,
                assignment_tag=assignment_tag,
            )
        )

    def _add_media_tag(self, tag: str) -> None:
        tags = self.side_content_widget.tag_cloud_widget.tags
        if tag.casefold() in {existing.casefold() for existing in tags}:
            return
        self._save_media_tags([*tags, tag], assignment_tag=tag)

    def _remove_media_tag(self, tag: str) -> None:
        tags = self.side_content_widget.tag_cloud_widget.tags
        updated_tags = [
            existing for existing in tags if existing.casefold() != tag.casefold()
        ]
        if len(updated_tags) != len(tags):
            self._save_media_tags(updated_tags)
