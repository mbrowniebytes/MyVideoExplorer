from __future__ import annotations

from collections.abc import Callable
from pathlib import PurePosixPath

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.folder_list.folder_list_header import FolderListHeader
from MyVideoExplorer.folder_list.folder_list_view import FolderListView
from MyVideoExplorer.folder_list.folder_navigation_controller import (
    FolderNavigationController,
)
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_nav_search.media_nav_search_widget import (
    MediaNavSearchWidget,
)
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_scan_handle import FileScanHandle
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.media_root_validation_handle import (
    MediaRootValidationHandle,
)
from MyVideoExplorer.utils.filesystem.media_root_validation_result import (
    MediaRootValidationResult,
)
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils

_EMPTY_STATE_NO_MEDIA_FOLDERS = ""


class FolderList(QWidget, ThemableMixin):
    clear_filter_requested = Signal()
    enqueue_playlist_requested = Signal()
    folder_navigation_requested = Signal(object)
    folder_selected_intent = Signal(object)
    folder_sort_changed = Signal(str)
    media_nav_clear_search_requested = Signal()
    media_nav_search_requested = Signal(object)

    def __init__(
        self,
        file_util: FileUtil,
        settings: Settings,
        log_util: LogUtil,
        lang: LangEn,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.log_util = log_util
        self.lang = lang
        self._ui_utils = UIUtils()
        self.folder_list_view = FolderListView(log_util=self.log_util, lang=self.lang)
        self.loading_label = QLabel(self.lang.ui.folder_list.loading, parent=self)
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.folder_list_view)
        self.stack.addWidget(self.loading_label)
        self.file_util = file_util
        self.settings = settings
        self.media_nav_search = MediaNavSearchWidget(settings, self, self.lang)
        self._saved_filter_selected = False
        self._quick_search_active = False
        self._signals_connected = False
        self._filtered_items: list[FileUtilModel] = []
        self._folder_refresh_generation = 0
        self._active_folder_scan: FileScanHandle | None = None
        self._active_root_validation: MediaRootValidationHandle | None = None
        self._container = QWidget(self)
        self.header = FolderListHeader(self.lang, parent=self)
        self.navigation_controller = FolderNavigationController()

    @property
    def title_label(self):
        return self.header.title_label

    @property
    def help_icon(self):
        return self.header.help_icon

    @property
    def backward_folder_button(self):
        return self.header.backward_folder_button

    @property
    def clear_filter_button(self):
        return self.header.clear_filter_button

    @property
    def forward_folder_button(self):
        return self.header.forward_folder_button

    @property
    def random_folder_button(self):
        return self.header.random_folder_button

    @property
    def media_nav_search_box(self) -> QLineEdit:
        return self.media_nav_search.media_nav_search_box

    def search_for_tag(
        self,
        tag: str,
        *,
        replace_selected_tags: bool = False,
        clear_query: bool = False,
    ) -> None:
        """Search for a tag while keeping the criteria policy inside the search feature."""
        self.media_nav_search.search_for_tag(
            tag,
            replace_selected_tags=replace_selected_tags,
            clear_query=clear_query,
        )

    def select_filter_sort_mode(self) -> None:
        """Select the header's sort mode that follows the active saved filter."""
        self.header.select_filter_sort_mode()

    def build(self) -> QWidget:
        self._container = self._build_container()
        layout = QVBoxLayout(self._container)

        self.header.backward_clicked.connect(self._on_backward_folder_clicked)
        self.header.clear_filter_clicked.connect(self._on_clear_filter)
        self.header.enqueue_playlist_requested.connect(self.enqueue_playlist_requested)
        self.header.sort_changed.connect(self.folder_sort_changed)
        self.header.sort_order_changed.connect(self._on_sort_order_changed)
        self.header.forward_clicked.connect(self._on_forward_folder_clicked)
        self.header.random_clicked.connect(self._on_random_folder_clicked)
        self.media_nav_search.search_requested.connect(self.media_nav_search_requested)
        self.media_nav_search.search_criteria_changed.connect(
            self.set_quick_search_active
        )
        self.media_nav_search.clear_search_requested.connect(
            self.media_nav_clear_search_requested
        )

        layout.addWidget(self.media_nav_search)
        layout.addWidget(self.header)
        layout.addWidget(self.stack)
        self.folder_list_view.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._update_help_tooltip()

        if not self._get_configured_media_roots():
            self._show_no_media_folders()
        else:
            self.folder_list_view.show_loading_state()
            self.stack.setCurrentWidget(self.loading_label)

        self.folder_list_view.apply_theme()
        self.connect_sigs()
        return self._container

    def _update_help_tooltip(self) -> None:
        if not self.settings:
            return

        num_folders = len(self.settings.settings_data_model.media_configs)
        strings = self.lang.ui.folder_list
        if self.settings.settings_data_model.db_enabled():
            database_label = strings.database if num_folders == 1 else strings.databases
            loading_source = f"{num_folders} {database_label}"
        else:
            loading_source = strings.file_system

        tooltip = self.lang.ui.folder_list.tooltip.format(
            count=num_folders,
            plural=strings.folder if num_folders == 1 else strings.folders,
            source=loading_source,
        )
        self.help_icon.setToolTip(tooltip)

    def _build_container(self) -> QWidget:
        container = QWidget(self)
        container.setObjectName("folderListContainer")
        container.setMinimumWidth(150)
        container.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding
        )
        container.setStyleSheet(APP_THEME.container_qss())
        return container

    def refresh(self, folder_path: str, force: bool = False) -> None:
        self._cancel_folder_tasks()
        self._folder_refresh_generation += 1
        generation = self._folder_refresh_generation
        roots = self._get_configured_media_roots()
        if not roots:
            self._show_no_media_folders()
            return

        validation_handle: MediaRootValidationHandle | None = None
        validation_finished = False

        def finish_validation() -> None:
            nonlocal validation_finished
            validation_finished = True
            if self._active_root_validation is validation_handle:
                self._active_root_validation = None

        def _on_validation_complete(result: MediaRootValidationResult) -> None:
            finish_validation()
            if generation != self._folder_refresh_generation:
                return
            for issue in result.issues:
                self.log_util.error(
                    f"Could not validate media root {issue.path}: {issue.message}"
                )
            if not result.valid_roots:
                self._show_no_media_folders()
                return
            if not folder_path:
                self.folder_list_view.show_empty_state()
                self.stack.setCurrentWidget(self.folder_list_view)
                self._update_button_states()
                return

            if not force and self.folder_list_view.count() > 0:
                before_row = self.folder_list_view.currentRow()
                self.folder_list_view.set_selected_folder(folder_path)
                if self.folder_list_view.currentRow() >= 0:
                    if self.folder_list_view.currentRow() != before_row:
                        item = self.folder_list_view.currentItem()
                        if item is not None:
                            self.folder_list_view.scrollToItem(item)
                    return

            self.update_folder_list_by_path(folder_path)

        def _on_validation_error(error: Exception) -> None:
            finish_validation()
            if generation == self._folder_refresh_generation:
                self.show_scan_error(str(error))

        validation_handle = self.file_util.validate_media_roots_async(
            roots,
            on_complete=_on_validation_complete,
            on_error=_on_validation_error,
            on_cancelled=finish_validation,
        )
        if not validation_finished:
            self._active_root_validation = validation_handle

    def _handle_folder_selected_intent(self, payload: SignalPayload) -> None:
        self.folder_selected_intent.emit(payload)
        self.log_util.debug(f"folder_selected_intent emitted for: {payload.data}")

    def connect_sigs(self) -> None:
        if self._signals_connected:
            return
        self.folder_list_view.folder_selected.connect(
            self._handle_folder_selected_intent
        )
        if self.settings:
            self.settings.settings_data_model.settings_changed.connect(
                lambda _: self._update_help_tooltip()
            )
        self._signals_connected = True

    def set_selected_folder(self, folder_path: str) -> None:
        self.folder_list_view.set_selected_folder(folder_path)
        self._add_to_history(folder_path)
        # Important: Don't call refresh here as it might trigger a full rebuild

    def show_loading_state(self, folders: list[str] | None = None) -> None:
        self.stack.setCurrentWidget(self.loading_label)
        self.folder_list_view.show_loading_state(folders)
        self._update_button_states()

    def select_next_folder(self, step: int = 1) -> None:
        self.folder_list_view.select_next_folder(step)

    def refresh_icons(self) -> None:
        self.folder_list_view.refresh_icons(self._get_icon_for_path)

    def _get_configured_media_roots(self) -> tuple[str, ...]:
        """Return a snapshot of non-empty configured root paths."""
        if not self.settings:
            return ()
        roots: list[str] = []
        for config in self.settings.settings_data_model.media_configs:
            path = config.get("path", "")
            if path:
                roots.append(path)
        return tuple(roots)

    def _show_no_media_folders(self) -> None:
        self.folder_list_view.show_empty_state(
            message=self.lang.ui.folder_list.empty_state_no_media
        )
        self.stack.setCurrentWidget(self.folder_list_view)
        self._update_button_states()

    # used by tests
    def update_folder_list_by_path(
        self, path: str, on_complete: Callable[[], None] | None = None
    ) -> None:
        """Loads folders from a path and updates the view."""
        self._cancel_folder_tasks()
        self._folder_refresh_generation += 1
        generation = self._folder_refresh_generation
        self.show_loading_state([path])
        scan_handle: FileScanHandle | None = None
        scan_finished = False

        def finish_scan() -> None:
            nonlocal scan_finished
            scan_finished = True
            if self._active_folder_scan is scan_handle:
                self._active_folder_scan = None

        def _on_scan_complete(items: list[FileUtilModel]) -> None:
            finish_scan()
            if generation != self._folder_refresh_generation:
                return
            self.populate_view(
                items,
                on_complete=lambda _: on_complete() if on_complete else None,
            )

        def _on_scan_error(error: FileScanFailure) -> None:
            finish_scan()
            if generation == self._folder_refresh_generation:
                self.show_scan_error(str(error))

        def _on_scan_cancelled() -> None:
            finish_scan()

        scan_handle = self.file_util.get_files_from_path_async(
            path,
            on_complete=_on_scan_complete,
            on_error=_on_scan_error,
            on_cancelled=_on_scan_cancelled,
        )
        if not scan_finished:
            self._active_folder_scan = scan_handle

    def _cancel_folder_scan(self) -> None:
        if self._active_folder_scan is not None:
            self._active_folder_scan.cancel()
            self._active_folder_scan = None

    def _cancel_root_validation(self) -> None:
        if self._active_root_validation is not None:
            self._active_root_validation.cancel()
            self._active_root_validation = None

    def _cancel_folder_tasks(self) -> None:
        self._cancel_root_validation()
        self._cancel_folder_scan()

    def show_scan_error(self, message: str) -> None:
        """Replace the loading state with an actionable incomplete-scan message."""
        self._folder_refresh_generation += 1
        self.folder_list_view.show_empty_state(
            message=self.lang.ui.folder_list.scan_error.format(message=message)
        )
        self.stack.setCurrentWidget(self.folder_list_view)
        self._update_button_states()

    # used by tests
    def update_folder_list_by_items(self, items: list[FileUtilModel]) -> None:
        """Updates the view with a list of items."""
        self._cancel_folder_tasks()
        self.populate_view(items)

    def close_accessibility_checks(self) -> bool:
        """Cancel and drain folder accessibility checks during teardown."""
        return self.folder_list_view.shutdown_accessibility_checks()

    def apply_theme(self) -> None:
        self.folder_list_view.apply_theme()
        font = QFont(APP_THEME.font_family, APP_THEME.font_size)

        self._container.setStyleSheet(APP_THEME.container_qss())
        self._container.setFont(font)
        self.folder_list_view.setFont(font)

        self.title_label.setStyleSheet(APP_THEME.label_qss())
        self.help_icon.setStyleSheet(
            APP_THEME.label_qss("small")
            + "; border: 1px solid palette(text); border-radius: 8px;"
        )

    def populate_view(
        self,
        items: list[FileUtilModel],
        on_complete: Callable[[list[FileUtilModel]], None] | None = None,
    ) -> list[str]:
        """Sorts and populates the FolderListView."""
        self._folder_refresh_generation += 1
        self._filtered_items = items
        if not items and not self._get_configured_media_roots():
            self._show_no_media_folders()
            if on_complete is not None:
                on_complete([])
            return []

        def _on_populate_complete(items_result):
            self._update_button_states()
            self.stack.setCurrentWidget(self.folder_list_view)
            if on_complete:
                on_complete(items_result)

        self.folder_list_view.populate_view(
            items,
            get_icon_func=self._get_icon_for_path,
            on_complete=_on_populate_complete,
            sort_option=str(self.header.sort_combo.currentData() or "default"),
            sort_order=str(self.header.sort_order_combo.currentData() or "asc"),
        )
        return self.folder_list_view.folder_paths()

    def _on_sort_order_changed(self, _sort_order: str) -> None:
        if self._filtered_items:
            self.populate_view(self._filtered_items)

    def _get_icon_for_path(self, path: str) -> str:
        if not self.settings:
            return "fa6s.folder"

        matching_roots: list[tuple[int, str]] = []
        for config in self.settings.settings_data_model.media_configs:
            cfg_path = config.get("path", "")
            if not cfg_path:
                continue
            root_identity = FileUtils.path_identity(cfg_path)
            if FileUtils.is_same_or_descendant(path, cfg_path):
                matching_roots.append(
                    (
                        len(PurePosixPath(root_identity).parts),
                        config.get("icon", "fa6s.folder"),
                    )
                )

        return max(matching_roots, default=(0, "fa6s.folder"))[1]

    def _emit_folder_navigation_requested(self, folder_path: str) -> None:
        payload = SignalPayload(
            data=folder_path,
            sender=self.__class__.__name__,
            name="Folder Navigation Requested",
            description="Emitted when the user requests navigation to a different folder.",
            flow=SignalFlow.USER_INPUT,
        )
        self.folder_navigation_requested.emit(payload)

    def _on_backward_folder_clicked(self) -> None:
        """Handle button click to navigate to prior folder."""
        try:
            folder_path = self.navigation_controller.get_backward_folder()
            if folder_path:
                self._emit_folder_navigation_requested(folder_path)
                self._update_button_states()

        except (IndexError, ValueError) as e:
            self.log_util.error(f"Error navigating to backward folder: {e}")

    def _on_forward_folder_clicked(self) -> None:
        """Handle button click to navigate to forward folder."""
        try:
            folder_path = self.navigation_controller.get_forward_folder()
            if folder_path:
                self._emit_folder_navigation_requested(folder_path)
                self._update_button_states()

        except (IndexError, ValueError) as e:
            self.log_util.error(f"Error navigating to forward folder: {e}")

    def _on_random_folder_clicked(self) -> None:
        """Handle button click to navigate to a random folder."""
        try:
            valid_folders = []
            for row in range(self.folder_list_view.count()):
                item = self.folder_list_view.item(row)
                path = item.data(Qt.ItemDataRole.UserRole)
                if path:
                    valid_folders.append(path)

            folder_path = self.navigation_controller.select_random_folder(valid_folders)
            if folder_path:
                self._emit_folder_navigation_requested(folder_path)
        except (IndexError, ValueError) as e:
            self.log_util.error(f"Error navigating to random folder: {e}")

    def _update_button_states(self) -> None:
        self.header.backward_folder_button.setEnabled(
            self.navigation_controller.can_go_backward()
        )
        self.header.forward_folder_button.setEnabled(
            self.navigation_controller.can_go_forward()
        )

        has_folders = self.folder_list_view.has_folders()
        if self.header.random_folder_button.isEnabled() != has_folders:
            self.header.random_folder_button.setEnabled(has_folders)

    def _on_clear_filter(self) -> None:
        """Clear both the saved filter selection and the quick search criteria."""
        self.media_nav_search.clear_search()
        self.clear_filter_requested.emit()

    def set_clear_filter_enabled(self, enabled: bool) -> None:
        self._saved_filter_selected = enabled
        self._update_clear_filter_button()

    def set_filter_sort_label(self, label: str) -> None:
        self.header.set_filter_sort_label(label)

    def set_quick_search_active(self, active: bool) -> None:
        self._quick_search_active = active
        self._update_clear_filter_button()

    def _update_clear_filter_button(self) -> None:
        self.header.clear_filter_button.setEnabled(
            self._saved_filter_selected or self._quick_search_active
        )

    def _add_to_history(self, folder_path: str) -> None:
        if folder_path:
            self.navigation_controller.add_to_history(folder_path)
        self._update_button_states()
