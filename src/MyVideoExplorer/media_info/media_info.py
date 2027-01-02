from __future__ import annotations

import time

from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QVBoxLayout, QWidget

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.media_info.media_info_view import MediaInfoView
from MyVideoExplorer.media_info.nfo_parse_worker import NfoParseWorker
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.media_info_tabs.media_info_tab import MediaInfoTab
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class MediaInfo(QWidget, ThemableMixin):
    NFO_WORKER_SHUTDOWN_TIMEOUT_MS = 2000

    play_video_requested = Signal(object)

    def __init__(
        self,
        media_info_view: MediaInfoView,
        media_info_side_view: MediaInfoSideView,
        log_util: LogUtil,
    ) -> None:
        super().__init__()
        self.log_util = log_util
        self._ui_utils = UIUtils()

        self.media_info_view = media_info_view
        self.media_info_side_view = media_info_side_view

        self.current_folder_path: str = ""
        self.current_image_path: str = ""
        self.current_tab_id: MediaInfoTab | None = None
        self._are_child_signals_connected = False
        self._nfo_generation = 0
        self._active_nfo_worker: NfoParseWorker | None = None
        self._retained_nfo_workers: set[NfoParseWorker] = set()
        self._closed = False

        self.media_info_layout = self._ui_utils.apply_compact_layout(self, QVBoxLayout)

        # Backward-compatible aliases for existing tests/callers.
        self.folder_path = self.current_folder_path
        self.image_path = self.current_image_path
        self.media_info: QWidget = self

    def build(self) -> QWidget:
        if self.media_info_layout.indexOf(self.media_info_view) == -1:
            self.media_info_layout.addWidget(self.media_info_view)

        self._connect_child_signals()
        return self

    def refresh(
        self,
        folder_path: str,
        tab_id: MediaInfoTab,
        image_path: str | None = None,
    ) -> None:
        """Refresh folder metadata and optionally update the selected image path.

        Omit ``image_path`` to retain the current selection; pass an empty string
        when the selection is explicitly cleared.
        """
        if self._closed:
            return
        if image_path is not None:
            self.set_image_path(image_path)

        if self._is_current_selection(folder_path=folder_path, tab_id=tab_id):
            return

        self.current_folder_path = folder_path
        self.current_tab_id = tab_id
        self._nfo_generation += 1
        generation = self._nfo_generation
        self._cancel_active_nfo_worker()

        # Backward-compatible alias.
        self.folder_path = self.current_folder_path

        self.media_info_view.clear_nfo()
        self.media_info_side_view.clear_nfo()
        if not folder_path:
            return

        worker = NfoParseWorker(
            self.media_info_view.nfo_parse_util,
            generation,
            folder_path,
            parent=self,
        )
        self._active_nfo_worker = worker
        self._retained_nfo_workers.add(worker)
        worker.completed.connect(self._on_nfo_parse_completed)
        worker.failed.connect(self._on_nfo_parse_failed)
        worker.finished.connect(lambda worker=worker: self._release_nfo_worker(worker))
        worker.start()

    def _on_nfo_parse_completed(
        self, generation: int, folder_path: str, movie_info: object
    ) -> None:
        if (
            self._closed
            or generation != self._nfo_generation
            or folder_path != self.current_folder_path
        ):
            return
        if movie_info is not None and not isinstance(movie_info, dict):
            self._on_nfo_parse_failed(
                generation, folder_path, "NFO parser returned invalid data"
            )
            return
        self.media_info_view.set_movie_info(movie_info)
        self.media_info_side_view.set_movie_info(movie_info)

    def _on_nfo_parse_failed(
        self, generation: int, folder_path: str, error: str
    ) -> None:
        if (
            self._closed
            or generation != self._nfo_generation
            or folder_path != self.current_folder_path
        ):
            return
        self.log_util.error(f"Failed to parse NFO in {folder_path}: {error}")
        self.media_info_view.set_movie_info(None)
        self.media_info_side_view.set_movie_info(None)

    def _cancel_active_nfo_worker(self) -> None:
        if self._active_nfo_worker is not None:
            self._active_nfo_worker.cancel()
            self._active_nfo_worker = None

    def _release_nfo_worker(self, worker: NfoParseWorker) -> None:
        self._retained_nfo_workers.discard(worker)
        if self._active_nfo_worker is worker:
            self._active_nfo_worker = None
        worker.deleteLater()

    def shutdown_nfo_workers(self) -> bool:
        """Cancel and bounded-wait for retained metadata parse workers."""
        self._closed = True
        self._nfo_generation += 1
        deadline = time.monotonic() + self.NFO_WORKER_SHUTDOWN_TIMEOUT_MS / 1000
        workers = tuple(self._retained_nfo_workers)
        for worker in workers:
            worker.cancel()

        overdue = False
        for worker in workers:
            remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
            try:
                overdue = not worker.wait(remaining_ms) or overdue
            except RuntimeError:
                continue
        return not overdue

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.shutdown_nfo_workers():
            event.accept()
        else:
            event.ignore()

    def set_image_path(self, image_path: str) -> None:
        self.current_image_path = image_path

        # Backward-compatible alias.
        self.image_path = self.current_image_path

        if self.log_util:
            self.log_util.debug(
                f"MediaInfo image path set to: {self.current_image_path}"
            )

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        self.media_info_view.apply_theme()
        self.media_info_side_view.apply_theme()

    def _connect_child_signals(self) -> None:
        if self._are_child_signals_connected:
            return

        self.media_info_view.info_play_video_btn_clicked.connect(
            self._emit_play_video_requested
        )
        self.media_info_side_view.info_side_play_video_btn_clicked.connect(
            self._emit_play_video_requested
        )
        self._are_child_signals_connected = True

    def _is_current_selection(self, folder_path: str, tab_id: MediaInfoTab) -> bool:
        return self.current_folder_path == folder_path and self.current_tab_id == tab_id

    def _emit_play_video_requested(self, payload: SignalPayload | None = None) -> None:
        """Forward child play requests using this wrapper's selected image path.

        Child payloads signal the user's intent; the wrapper owns the canonical
        image selection and publishes it as the outgoing payload data.
        """
        if payload is None:
            # Handle potential None if necessary, or create a default payload
            # Based on the usage, it seems a payload *should* be provided.
            # Assuming for now we just return if no payload
            return
        self.play_video_requested.emit(
            SignalPayload(
                data=self.current_image_path,
                sender=self.__class__.__name__,
                name="Play Video Requested",
                description="Emitted when play video is requested from child views.",
                flow=SignalFlow.USER_INPUT,
            )
        )

        self.log_util.debug(
            f"MediaInfo play video requested for image path: {self.current_image_path}"
        )
