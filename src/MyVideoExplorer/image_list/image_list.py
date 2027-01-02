from __future__ import annotations

import pathlib
import threading
import time
import weakref

from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent, QFont, QImage
from PySide6.QtWidgets import QWidget

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.image_list.image_decode_worker import ImageDecodeWorker
from MyVideoExplorer.image_list.image_list_view import ImageListView
from MyVideoExplorer.image_list.image_scan_result import ImageScanResult
from MyVideoExplorer.image_list.image_scan_worker import ImageScanWorker
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.text.str_util import StrUtil

IMAGE_WORKER_SHUTDOWN_TIMEOUT_MS = 2000


class ImageList(QWidget, ThemableMixin):
    wheel_step = Signal(object)
    context_menu_requested = Signal(object)
    double_click_requested = Signal(object)
    image_selected_intent = Signal(object)

    def __init__(
        self,
        file_util: FileUtil,
        settings: Settings,
        nfo_parse_util: NfoParseUtil,
        str_util: StrUtil,
        image_list_view: ImageListView,
        file_list: FileList,
        log_util: LogUtil,
        lang: LangEn,
    ) -> None:
        super().__init__()
        self.log_util = log_util
        self.settings = settings
        self.lang = lang
        self.nfo_parse_util = nfo_parse_util
        self.file_util = file_util
        self.str_util = str_util
        self.image_list: QWidget
        self.images: list[str] = []
        self.selected_image_index = -1
        self.selected_image_path = ""
        self.image_list_view = image_list_view
        self.image_list_view.file_list = file_list
        self._signals_connected = False
        self._image_scan_generation = 0
        self._active_image_scan: ImageScanWorker | None = None
        self._active_image_scan_cancel_event: threading.Event | None = None
        self._retained_image_scans: set[ImageScanWorker] = set()
        self._image_decode_generation = 0
        self._active_image_decode: ImageDecodeWorker | None = None
        self._retained_image_decodes: set[ImageDecodeWorker] = set()

    def set_selected_image(self, image_path: str) -> None:
        if not image_path:
            self._reset_image_state()
            self._clear_preview()
            return

        if self._is_selected_image(image_path):
            return

        if self._select_existing_image(image_path):
            return
        self._load_folder_images(image_path)

    def build(self):
        self.image_list = self.image_list_view.build()
        if not self._has_valid_media_folders():
            self.image_list_view.show_empty_state(
                self.lang.ui.image_list.empty_state_no_media
            )
        else:
            self.clear_nfo()
        self._connect_internal_sigs()
        return self.image_list

    def _handle_wheel_step(self, payload: SignalPayload) -> None:
        new_payload = SignalPayload(
            data=payload.data,
            sender=self.__class__.__name__,
            name="Wheel Step",
            description="Emitted when mouse wheel moves in ImageList.",
            flow=SignalFlow.COMPONENT_INTERACTION,
        )
        self.wheel_step.emit(new_payload)
        self.log_util.debug(f"wheel_step emitted with: {payload.data}")

    def _handle_right_click(self, payload: SignalPayload) -> None:
        new_payload = SignalPayload(
            data=None,
            sender=self.__class__.__name__,
            name="Context Menu Requested",
            description="Emitted when right click in ImageList.",
            flow=SignalFlow.COMPONENT_INTERACTION,
        )
        self.context_menu_requested.emit(new_payload)
        self.log_util.debug("context_menu_requested emitted")

    def _handle_double_click(self, payload: SignalPayload) -> None:
        new_payload = SignalPayload(
            data=None,
            sender=self.__class__.__name__,
            name="Double Click Requested",
            description="Emitted when double click in ImageList.",
            flow=SignalFlow.COMPONENT_INTERACTION,
        )
        self.double_click_requested.emit(new_payload)
        self.log_util.debug("double_click_requested emitted")

    def _connect_internal_sigs(self):
        if self._signals_connected:
            return
        self.image_list_view.wheel_step.connect(self._handle_wheel_step)
        self.image_list_view.context_menu_requested.connect(self._handle_right_click)
        self.image_list_view.double_click_requested.connect(self._handle_double_click)
        self._signals_connected = True

    def refresh(self, folder_path: str | None, force: bool = False) -> None:
        """Reload images when the folder changes or a refresh is forced.

        A forced same-folder refresh keeps the current image if it is still
        present, otherwise falling back to the folder poster or first image.
        """
        current_folder = self.property("current_folder")
        if current_folder == folder_path and not force:
            return

        preferred_image_path = (
            self.selected_image_path
            if force and current_folder == folder_path
            else None
        )
        self.setProperty("current_folder", folder_path)
        self.update_image_from_folder(
            folder_path or "", preferred_image_path=preferred_image_path
        )

    def request_next_image(self, step: int = 1) -> None:
        """Move cyclically by ``step`` images and publish the chosen image.

        Without a selection, positive steps start at the first image and
        negative steps start from the last; zero selects the first image.
        """
        if not self.images:
            return

        nbr_images = len(self.images)
        if 0 <= self.selected_image_index < nbr_images:
            new_index = (self.selected_image_index + step) % nbr_images
        elif step > 0:
            new_index = (step - 1) % nbr_images
        elif step < 0:
            new_index = step % nbr_images
        else:
            new_index = 0

        image_path = self.images[new_index]
        if not image_path:
            return

        self.selected_image_index = new_index
        self.selected_image_path = image_path
        self._start_image_decode(image_path)
        payload = SignalPayload(
            data=image_path,
            sender=self.__class__.__name__,
            name="Image Selected Intent",
            description="Emitted when an image selection is intended.",
            flow=SignalFlow.USER_INPUT,
        )
        self.image_selected_intent.emit(payload)
        self.log_util.debug(f"image_selected_intent emitted for: {image_path}")

    def clear_nfo(self) -> None:
        self.image_list_view.clear_nfo()

    def build_nfo(self, folder_path: str) -> None:
        nfo = self.nfo_parse_util.parse_nfo_folder(folder_path)
        self.image_list_view.build_nfo(nfo)

    def _reset_image_state(self) -> None:
        self._image_scan_generation += 1
        self._cancel_active_image_scan()
        self._image_decode_generation += 1
        self._cancel_active_image_decode()
        self.images = []
        self.selected_image_index = -1
        self.selected_image_path = ""

    def _clear_preview(self) -> None:
        self.image_list_view.load_pixmap(None)

    def _load_folder_images(self, image_path: str) -> bool:
        if not image_path or not self.file_util.is_image_file(image_path):
            self._reset_image_state()
            self._clear_preview()
            return False

        folder_path = FileUtils.parent(image_path)
        self._start_image_scan(folder_path, preferred_image_path=image_path)
        return True

    def update_image_from_item(self, image_path: str) -> None:
        if self._is_selected_image(image_path):
            return
        if self._select_existing_image(image_path):
            return
        self._load_folder_images(image_path)

    def _is_selected_image(self, image_path: str) -> bool:
        return bool(
            image_path
            and self.selected_image_path
            and FileUtils.path_identity(image_path)
            == FileUtils.path_identity(self.selected_image_path)
        )

    def _select_existing_image(self, image_path: str) -> bool:
        if not image_path:
            return False
        image_key = FileUtils.path_identity(image_path)
        current_folder = self.property("current_folder")
        if current_folder and FileUtils.path_identity(
            FileUtils.parent(image_path)
        ) != FileUtils.path_identity(current_folder):
            return False

        for index, known_path in enumerate(self.images):
            if FileUtils.path_identity(known_path) != image_key:
                continue
            self.selected_image_index = index
            self.selected_image_path = known_path
            self._start_image_decode(known_path)
            return True
        return False

    def _start_image_decode(self, image_path: str) -> None:
        self._image_decode_generation += 1
        generation = self._image_decode_generation
        self._cancel_active_image_decode()
        self.image_list_view.show_loading_state()

        worker = ImageDecodeWorker(generation, image_path, parent=self)
        self._active_image_decode = worker
        self._retained_image_decodes.add(worker)
        worker.completed.connect(self._on_image_decoded)
        worker.failed.connect(self._on_image_decode_failed)
        worker.finished.connect(
            lambda worker=worker: self._release_image_decode(worker)
        )
        worker.start()

    def _on_image_decoded(
        self, generation: int, image_path: str, image: object
    ) -> None:
        if (
            generation != self._image_decode_generation
            or image_path != self.selected_image_path
            or not isinstance(image, QImage)
        ):
            return
        self._active_image_decode = None
        self.image_list_view.load_qimage(image_path, image)

    def _on_image_decode_failed(
        self, generation: int, image_path: str, error: str
    ) -> None:
        if (
            generation != self._image_decode_generation
            or image_path != self.selected_image_path
        ):
            return
        self._active_image_decode = None
        self.log_util.error(f"Failed to decode image {image_path}: {error}")
        self.image_list_view.load_qimage(image_path, None)

    def _release_image_decode(self, worker: ImageDecodeWorker) -> None:
        self._retained_image_decodes.discard(worker)
        if self._active_image_decode is worker:
            self._active_image_decode = None
        worker.deleteLater()

    def update_image_from_folder(
        self, folder_path: str, preferred_image_path: str | None = None
    ) -> None:
        if not folder_path:
            self._reset_image_state()
            if not self._has_valid_media_folders():
                self.image_list_view.show_empty_state(
                    self.lang.ui.image_list.empty_state_no_media
                )
            else:
                self.image_list_view.show_empty_state()
            return

        if not FileUtils.is_dir_accessible(folder_path):
            self._reset_image_state()
            self.image_list_view.show_empty_state(
                self.lang.ui.image_list.empty_state_missing_folder
            )
            return

        self._start_image_scan(folder_path, preferred_image_path)

    def _start_image_scan(
        self,
        folder_path: str,
        preferred_image_path: str | None = None,
    ) -> None:
        self._image_decode_generation += 1
        self._cancel_active_image_decode()
        self._image_scan_generation += 1
        generation = self._image_scan_generation
        self._cancel_active_image_scan()
        cancel_event = threading.Event()
        worker = ImageScanWorker(
            self.file_util,
            folder_path,
            cancel_event,
            self.nfo_parse_util,
            preferred_image_path,
        )
        self._active_image_scan = worker
        self._active_image_scan_cancel_event = cancel_event
        self._retained_image_scans.add(worker)
        worker_reference = weakref.ref(worker)

        def release_worker() -> None:
            retained_worker = worker_reference()
            if retained_worker is not None:
                self._retained_image_scans.discard(retained_worker)

        def completed(result: object) -> None:
            if generation != self._image_scan_generation:
                return
            if not isinstance(result, ImageScanResult):
                return
            images = result.images
            if not isinstance(images, list):
                return
            self._active_image_scan = None
            self._active_image_scan_cancel_event = None
            self.images = images
            self.selected_image_index = -1
            self.selected_image_path = ""

            if not images:
                self.image_list_view.show_empty_state()
                return

            if isinstance(preferred_image_path, str) and preferred_image_path in images:
                selected_image = preferred_image_path
            else:
                selected_image = (
                    result.poster_path
                    if isinstance(result.poster_path, str)
                    and result.poster_path in images
                    else images[0]
                )
            self.selected_image_path = selected_image
            self.selected_image_index = images.index(selected_image)
            self.image_list_view.load_qimage(selected_image, result.image_data)
            self.image_list_view.build_nfo(result.nfo)

        def failed(error: str) -> None:
            if generation != self._image_scan_generation:
                return
            self._active_image_scan = None
            self._active_image_scan_cancel_event = None
            self._reset_image_state()
            self.log_util.error(f"Failed to discover images in {folder_path}: {error}")
            self.image_list_view.show_empty_state(
                self.lang.ui.image_list.empty_state_scan_failed
            )

        def cancelled() -> None:
            if self._active_image_scan is worker:
                self._active_image_scan = None
                self._active_image_scan_cancel_event = None

        worker.finished.connect(release_worker)
        worker.completed.connect(completed)
        worker.failed.connect(failed)
        worker.cancelled.connect(cancelled)
        worker.start()

    def _cancel_active_image_scan(self) -> None:
        if self._active_image_scan is not None:
            self._active_image_scan.cancel()
            self._active_image_scan = None
        self._active_image_scan_cancel_event = None

    def _cancel_active_image_decode(self) -> None:
        if self._active_image_decode is not None:
            self._active_image_decode.cancel()
            self._active_image_decode = None

    def close_image_scans(
        self,
        timeout_ms: int = IMAGE_WORKER_SHUTDOWN_TIMEOUT_MS,
    ) -> tuple[object, ...]:
        """Cancel image workers and wait only within a shared shutdown deadline."""
        self._image_scan_generation += 1
        self._cancel_active_image_scan()
        self._image_decode_generation += 1
        self._cancel_active_image_decode()
        for worker in tuple(self._retained_image_scans):
            worker.cancel()
        for worker in tuple(self._retained_image_decodes):
            worker.cancel()
        deadline = time.monotonic() + timeout_ms / 1000
        overdue: list[object] = []
        workers = tuple(self._retained_image_scans) + tuple(
            self._retained_image_decodes
        )
        for worker in workers:
            try:
                if not worker.isRunning():
                    continue
                remaining_ms = max(0, int((deadline - time.monotonic()) * 1000))
                if not worker.wait(remaining_ms):
                    overdue.append(worker)
            except RuntimeError:
                continue
        if not overdue:
            self._retained_image_scans.clear()
            self._retained_image_decodes.clear()
        return tuple(overdue)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.close_image_scans()
        event.accept()

    def _has_valid_media_folders(self) -> bool:
        """Return True if settings contains at least one existing media folder path."""
        if not self.settings:
            return False

        for config in self.settings.settings_data_model.media_configs:
            p = config.get("path", "")
            if p and pathlib.Path(p).is_dir():
                return True
        return False

    def apply_theme(self) -> None:
        self.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size))
        self.setStyleSheet(APP_THEME.container_qss())
        self.image_list_view.apply_theme()
