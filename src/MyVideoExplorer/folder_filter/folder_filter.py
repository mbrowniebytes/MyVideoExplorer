from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from copy import deepcopy
from time import perf_counter
from typing import Any, cast

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QAction, QStandardItemModel
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.db.filters.db_filter import DbFilter
from MyVideoExplorer.db.filters.db_filter_worker import (
    DbFilterWorker,
    retain_db_filter_worker,
)
from MyVideoExplorer.db.filters.db_filters import DbFilters
from MyVideoExplorer.db.filters.saved_filter import SavedFilterRecord
from MyVideoExplorer.db.query_cancellation import QueryCancellation
from MyVideoExplorer.folder_filter.filter_criteria_dialog import FilterCriteriaDialog
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.folder_filter.folder_filter_genre_combo_widget import (
    GenreComboWidget,
)
from MyVideoExplorer.folder_filter.folder_filter_table import FolderFilterTable
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.utils.filesystem.file_scan_failure import FileScanFailure
from MyVideoExplorer.utils.filesystem.file_scan_handle import FileScanHandle
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filtering.filter_criteria_validation_error import (
    FilterCriteriaValidationError,
)
from MyVideoExplorer.utils.filtering.filter_criteria_value import (
    FilterCriterion,
    validate_filter_criteria,
)
from MyVideoExplorer.utils.media.media_constants import DEFAULT_GENRES
from MyVideoExplorer.utils.ui.ui_utils import UIUtils
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.combo_boxes.checkbox_combo_box import CheckboxComboBox
from MyVideoExplorer.widgets.combo_boxes.combo_box_delegate import (
    GroupedComboBoxDelegate,
)
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox

_SHOW_ALL_FILTER_LABEL = "- Select a Filter (Showing All) -"
_SHOW_ALL_GROUPS_LABEL = "- All Groups -"
FILTER_WORKER_SHUTDOWN_TIMEOUT_MS = 2000
logger = logging.getLogger(__name__)


class FolderFilters(QWidget, ThemableMixin):
    filters_requested = Signal()
    saved_filter_selection_changed = Signal(bool)
    filter_sort_label_changed = Signal(str)
    filter_sort_option_changed = Signal(str)
    genre_changed = Signal(object)
    root_folder = Signal(object)
    loading_started = Signal(object)
    scan_failed = Signal(str)
    edit_filter_requested = Signal(str)

    GENRES = list(DEFAULT_GENRES)

    def __init__(
        self,
        filter_engine: FolderFilterEngine,
        file_util: FileUtil,
        settings: Settings,
        log_util,
        lang: LangEn,
    ):
        super().__init__()
        self.log_util = log_util
        self.lang = lang
        self._ui_utils = UIUtils()
        self.settings = settings

        self.clear_search_button = QToolButton(self)
        self.filter_criteria_button = QToolButton(self)
        self.genre_combo = GenreComboWidget(self.GENRES, parent=self)
        self.nav_combo = SelectComboBox(self)
        self.saved_filters_combo = SelectComboBox(self)
        self._selected_group_id: int | None = None  # None means "All Groups"
        self.genre_combo.setVisible(False)
        self.nav_combo.setVisible(False)
        self._criteria_popup: FilterCriteriaDialog | None = None

        # Media folder button with dropdown menu
        self.media_filter_button = ActionButton(
            self,
            icon_name="fa6s.video",
            tooltip=self.lang.ui.folder_filter.filter_by_media,
        )
        self.media_filter_combo = CheckboxComboBox(self, lang=self.lang)
        self._media_label_to_paths: dict[str, list[str]] = {}

        # Filter group button with dropdown menu
        self.filter_groups_button = ActionButton(
            self,
            icon_name="fa6s.filter",
            tooltip=self.lang.ui.folder_filter.select_filter_group,
        )
        self._filter_groups_menu: QMenu = QMenu(self)
        self._filter_group_actions: dict[int | None, QAction] = {}
        self.filter_table = FolderFilterTable(
            self.GENRES,
            self.settings.settings_data_model.media_configs,
            state=self.settings.settings_data_model,
            tag_store=getattr(self.settings, "tag_store", None),
            readonly=True,
        )
        self.filter_table.setParent(self)

        self.root_folders: list[str] = []
        self.folder_sort_option = "default"
        self._filter_request_id = 0
        self._active_scan_handle: FileScanHandle | None = None
        self._active_filter_worker: DbFilterWorker | None = None
        self._active_filter_callback: Callable[[list[FileUtilModel]], None] | None = (
            None
        )
        self._signals_connected = False
        self.folder_nav_filters_filter = filter_engine
        self.file_util = file_util
        self.db_filter = DbFilter(
            self.settings.settings_data_model,
            getattr(self.file_util, "path_utils", None) or FileUtils(),
        )

    def build(self) -> FolderFilters:
        filter_container = QWidget(self)

        self.build_nav_combo()
        self._build_filter_groups_combo()
        self._build_saved_filters_combo()
        self._build_filter_criteria_button()
        self._build_clear_search_button()
        self._build_media_combo()

        # Add saved filters and filter controls row
        saved_filters_layout = QHBoxLayout()
        self.media_filter_button.setFixedSize(35, 35)
        self.filter_groups_button.setFixedSize(35, 35)
        saved_filters_layout.addWidget(self.media_filter_button)
        saved_filters_layout.addWidget(self.filter_groups_button)
        saved_filters_layout.addWidget(self.saved_filters_combo, 1)
        saved_filters_layout.addWidget(self.filter_criteria_button)
        saved_filters_layout.addWidget(self.clear_search_button)

        filter_layout = QVBoxLayout(filter_container)
        filter_layout.setSpacing(4)
        filter_layout.setContentsMargins(2, 0, 2, 0)
        filter_layout.addLayout(saved_filters_layout)

        left_layout = QVBoxLayout(self)
        left_layout.addWidget(filter_container)
        left_layout.setContentsMargins(2, 0, 2, 0)

        self._connect_sigs()
        self.apply_theme()
        return self

    def build_nav_combo(self) -> None:
        self.nav_combo.blockSignals(True)
        self.nav_combo.clear()
        self.nav_combo.addItem(self.lang.ui.folder_filter.select_folder, userData="")
        for config in self.settings.settings_data_model.media_configs:
            label = config.get("label", "")
            if not label:
                label = config.get("path", "")
            self.nav_combo.addItem(label, userData=config["path"])

        self.nav_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.nav_combo.setMinimumHeight(40)
        self.nav_combo.blockSignals(False)

    def _build_clear_search_button(self) -> None:
        self.clear_search_button = self._make_tool_button(
            self.lang.ui.folder_filter.clear_filter, "fa6s.xmark"
        )
        self.clear_search_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        self.clear_search_button.setFixedWidth(40)
        self.clear_search_button.setEnabled(False)
        self.clear_search_button.clicked.connect(self._clear_filter)

    def _build_filter_criteria_button(self) -> None:
        self.filter_criteria_button = self._make_tool_button(
            self.lang.ui.folder_filter.view_filter_criteria, "fa6s.filter"
        )
        self.filter_criteria_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        self.filter_criteria_button.setFixedWidth(40)
        self.filter_criteria_button.setEnabled(False)
        self.filter_criteria_button.clicked.connect(self._show_filter_criteria)

    def _build_filter_groups_combo(self) -> None:
        """Build the filter groups menu for the filter group button."""
        self._filter_groups_menu.clear()
        self._filter_group_actions.clear()

        all_action = QAction(
            self.lang.ui.folder_filter.show_all_groups, self._filter_groups_menu
        )
        all_action.setCheckable(True)
        all_action.setChecked(self._selected_group_id is None)
        all_action.triggered.connect(lambda: self._on_filter_group_action(None))
        self._filter_group_actions[None] = all_action
        self._filter_groups_menu.addAction(all_action)

        groups = self.settings.settings_data_model.list_filter_groups()
        for group in groups:
            name = group.get("name", "")
            group_id = group.get("group_id")
            filter_count = group.get("filter_count", 0)
            label = f"{name} ({filter_count})" if filter_count else name
            action = QAction(label, self._filter_groups_menu)
            action.setCheckable(True)
            action.setChecked(self._selected_group_id == group_id)
            action.triggered.connect(
                lambda checked=False, gid=group_id: self._on_filter_group_action(gid)
            )
            self._filter_group_actions[group_id] = action
            self._filter_groups_menu.addAction(action)

        self.filter_groups_button.clicked.connect(self._show_filter_groups_menu)

    def _build_saved_filters_combo(self) -> None:
        self.saved_filters_combo.setEditable(True)
        self.saved_filters_combo.setToolTip(
            self.lang.ui.folder_filter.saved_filter_tooltip
        )
        self.saved_filters_combo.installEventFilter(self)
        line_edit = self.saved_filters_combo.lineEdit()
        if line_edit is not None:
            line_edit.installEventFilter(self)
        self._refresh_saved_filters_combo()
        self.saved_filters_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.saved_filters_combo.setMinimumHeight(35)
        self.saved_filters_combo.setItemDelegate(GroupedComboBoxDelegate())

    def _show_filter_groups_menu(self) -> None:
        """Show the filter groups dropdown menu for the button."""
        self._filter_groups_menu.exec(
            self.filter_groups_button.mapToGlobal(
                self.filter_groups_button.rect().bottomLeft()
            )
        )

    def _on_filter_group_action(self, group_id: int | None) -> None:
        """Handle filter group selection from the dropdown menu."""
        self._selected_group_id = group_id
        # Update check states
        for gid, action in self._filter_group_actions.items():
            action.setChecked(gid == group_id)
        self._refresh_saved_filters_combo()

    def _refresh_saved_filters_combo(self, *, reconcile: bool = True) -> None:
        combo = self.saved_filters_combo
        selected_name = (
            str(combo.currentData())
            if combo.currentIndex() > 0 and combo.currentData() != "__GROUP_HEADER__"
            else None
        )
        signals_were_blocked = combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem(self.lang.ui.folder_filter.show_all_filter, userData="")
            selected_folders = [
                str(path)
                for media_filter in self.collect_media_filters()
                for path in media_filter.get("value", [])
            ]
            saved = sorted(
                self.settings.settings_data_model.saved_filters,
                key=lambda item: str(item.get("name", "")).casefold(),
            )
            grouped_filters: dict[str, list[tuple[SavedFilterRecord, int | None]]] = {}
            for filter_cfg in saved:
                name = str(filter_cfg.get("name", ""))
                if not name or not filter_cfg.get("is_visible", True):
                    continue
                store = getattr(self.settings.settings_data_model, "filter_store", None)
                if isinstance(store, DbFilters):
                    count = store.get_display_count(name, selected_folders)
                else:
                    count = filter_cfg.get("total_count")
                if count is not None and count == 0:
                    continue
                if (
                    self._selected_group_id is not None
                    and filter_cfg.get("group_id") != self._selected_group_id
                ):
                    continue
                group_name = str(filter_cfg.get("group_name") or "Ungrouped")
                grouped_filters.setdefault(group_name, []).append((filter_cfg, count))

            for group_name, filter_entries in grouped_filters.items():
                header_index = combo.count()
                combo.addItem(f"📁 {group_name}", userData="__GROUP_HEADER__")
                model = cast(QStandardItemModel, combo.model())
                header_item = model.item(header_index)
                header_item.setFlags(
                    header_item.flags() & ~Qt.ItemFlag.ItemIsSelectable
                )
                for filter_cfg, count in filter_entries:
                    name = str(filter_cfg.get("name", ""))
                    label = f"{name} ({count})" if count is not None else name
                    combo.addItem(label, userData=name)

            selected_index = combo.findData(selected_name) if selected_name else 0
            combo.setCurrentIndex(max(0, selected_index))
        finally:
            combo.blockSignals(signals_were_blocked)

        new_selected_name = (
            str(combo.currentData()) if combo.currentIndex() > 0 else None
        )
        if reconcile and selected_name is not None and new_selected_name is None:
            self._load_saved_filter(combo.currentIndex())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        combo = self.saved_filters_combo
        line_edit = combo.lineEdit()
        if (
            watched in (combo, line_edit)
            and event.type() == QEvent.Type.MouseButtonPress
        ):
            # Consume the press so Qt does not start a second, conflicting popup
            # cycle. Open the popup from the release like a default combo box.
            return True
        if (
            watched in (combo, line_edit)
            and event.type() == QEvent.Type.MouseButtonRelease
        ):
            if not combo.view().isVisible():
                combo.blockSignals(True)
                combo.setEditText("")
                combo.blockSignals(False)
                combo.showPopup()
            return True
        return super().eventFilter(watched, event)

    def _resolve_filter_text(self, text: str) -> int:
        """Map typed combo text to a saved-filter item index (-1 when unknown).

        Prefers an exact case-insensitive match; otherwise accepts a unique
        prefix match so typing progressively selects the intended filter.
        Skips group header items.
        """
        wanted = text.strip().casefold()
        if not wanted:
            return -1

        combo = self.saved_filters_combo
        prefix_index = -1
        prefix_matches = 0
        for index in range(combo.count()):
            data = combo.itemData(index)
            # Skip group header items
            if data == "__GROUP_HEADER__":
                continue
            name = str(data or combo.itemText(index)).casefold()
            if name == wanted:
                return index
            if name.startswith(wanted):
                prefix_index = index
                prefix_matches += 1

        return prefix_index if prefix_matches == 1 else -1

    def _handle_filter_text(self, text: str) -> None:
        """Resolve typed filter names into a selection of the saved-filter combo."""
        index = self._resolve_filter_text(text)
        if index < 0 or index == self.saved_filters_combo.currentIndex():
            return
        self.saved_filters_combo.setCurrentIndex(index)

    def _make_tool_button(
        self, label: str, icon_name: str = "fa6s.folder"
    ) -> QToolButton:
        btn = ActionButton(self, icon_name=icon_name, tooltip=label)
        btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        return btn

    def _build_media_combo(self) -> None:
        """Build the media folder checkbox combo box from current settings."""
        label_to_paths: dict[str, list[str]] = {}
        for config in self.settings.settings_data_model.media_configs:
            label = config.get("label", "")
            path = config.get("path", "")
            if not path or not label:
                continue
            if label not in label_to_paths:
                label_to_paths[label] = []
            if path not in label_to_paths[label]:
                label_to_paths[label].append(path)

        self._media_label_to_paths = label_to_paths
        labels = sorted(label_to_paths.keys())
        self.media_filter_combo.set_items(labels)

        # Set initial selection based on current state
        selected_folders = set(self.settings.settings_data_model.selected_media_folders)
        selected_labels = [
            label
            for label, paths in label_to_paths.items()
            if any(p in selected_folders for p in paths)
        ]
        self.media_filter_combo.set_selected_items(selected_labels)

    def collect_media_filters(self) -> list[dict]:
        """Collect media folder filters from the checkbox combo box."""
        selected_labels = self.media_filter_combo.selected_items()
        filters: list[dict] = []
        for label in selected_labels:
            paths = self._media_label_to_paths.get(label, [])
            if paths:
                filters.append({"filter": "media", "value": paths})
        return filters

    def refresh_media_combo(self) -> None:
        """Rebuild the media folder combo box items on settings changes."""
        self._build_media_combo()

    def _show_media_filter_menu(self) -> None:
        """Show the media folder checkbox menu for the button."""
        self.media_filter_combo.show_popup(self.media_filter_button)

    def _connect_sigs(self) -> None:
        if self._signals_connected:
            return
        self.nav_combo.currentIndexChanged.connect(self._handle_media_selection)
        self.media_filter_button.clicked.connect(self._show_media_filter_menu)
        self.media_filter_combo.selection_changed.connect(
            self._on_media_filter_selection_changed
        )
        self.saved_filters_combo.currentIndexChanged.connect(self._load_saved_filter)
        self.saved_filters_combo.currentTextChanged.connect(self._handle_filter_text)
        self.saved_filters_combo.currentTextChanged.connect(
            self._update_clear_search_enabled
        )
        self.genre_combo.genre_changed.connect(
            lambda payload: self.genre_changed.emit(payload)
        )
        self.filter_table.genre_changed.connect(
            lambda payload: self.genre_changed.emit(payload)
        )
        self.filter_table.root_folder.connect(
            lambda payload: self.root_folder.emit(payload)
        )

        def refresh_all():
            current_filter_name = (
                str(self.saved_filters_combo.currentData())
                if self.saved_filters_combo.currentIndex() > 0
                and self.saved_filters_combo.currentData() != "__GROUP_HEADER__"
                else ""
            )
            self.build_nav_combo()
            self.refresh_media_combo()
            self._on_media_filter_selection_changed(notify=False)
            restored_index = (
                self.saved_filters_combo.findData(current_filter_name)
                if current_filter_name
                else 0
            )
            restored_index = max(restored_index, 0)
            self._load_saved_filter(restored_index, notify=False)
            self.settings.settings_data_model.media_folder_selection_changed.emit(
                self.settings.settings_data_model.selected_media_folders
            )
            self.filters_requested.emit()

        self.settings.settings_data_model.settings_changed.connect(refresh_all)
        self.settings.settings_data_model.filter_counts_changed.connect(
            self._refresh_saved_filters_combo
        )
        self._signals_connected = True

    def _update_clear_search_enabled(self, text: str) -> None:
        """Enable clear button only when search text exists."""
        self.clear_search_button.setEnabled(bool(text.strip()))

    def _clear_filter(self) -> None:
        """Clear the saved filter selection, criteria, and combo search text."""
        combo = self.saved_filters_combo
        if combo.currentIndex() == 0:
            self._load_saved_filter(0)
        else:
            combo.setCurrentIndex(0)

        line_edit = combo.lineEdit()
        if line_edit is not None:
            line_edit.clear()
            line_edit.setFocus()

    def _on_media_filter_selection_changed(
        self, _selected: list[str] | None = None, *, notify: bool = True
    ) -> None:
        selected_folders = [
            str(path)
            for media_filter in self.collect_media_filters()
            for path in media_filter.get("value", [])
        ]
        state = self.settings.settings_data_model
        state.selected_media_folders = selected_folders
        if notify:
            state.media_folder_selection_changed.emit(selected_folders)
        self._refresh_saved_filters_combo(reconcile=notify)
        if notify:
            self.filters_requested.emit()

    def _handle_media_selection(self, index: int) -> None:
        if index < 0:
            return

        path_from_settings = self.nav_combo.itemData(index)
        if not path_from_settings:
            return

        payload = SignalPayload(
            data=path_from_settings,
            sender=self.__class__.__name__,
            name="Root Folder Changed",
            description="Emitted when a root folder is selected in FolderFilter.",
            flow=SignalFlow.USER_INPUT,
        )
        self.root_folder.emit(payload)

    def _load_saved_filter(self, index: int, *, notify: bool = True) -> None:
        # Skip group header items
        data = self.saved_filters_combo.itemData(index)
        if data == "__GROUP_HEADER__":
            return

        has_filter = index > 0
        filters = None
        sort_option = "default"
        if has_filter:
            name = str(data or self.saved_filters_combo.itemText(index))
            for filter_cfg in self.settings.settings_data_model.saved_filters:
                if filter_cfg.get("name") == name:
                    filters = filter_cfg.get("filters")
                    sort_option = str(filter_cfg.get("sort_option", "default"))
                    break

        self.filter_table.setRowCount(0)
        if has_filter and filters:
            for filter_item in filters:
                self.filter_table.add_filter(
                    str(filter_item["filter"]), filter_item["value"]
                )
        self.filter_table._check_empty_state()

        # Publish only after the visible selection and criteria are coherent.
        self.filter_criteria_button.setEnabled(has_filter)
        self.saved_filter_selection_changed.emit(has_filter)
        self.filter_sort_label_changed.emit(
            self._sort_option_label(sort_option)
            if has_filter
            else self.lang.ui.folder_filter.default_sort
        )
        self.filter_sort_option_changed.emit(sort_option)
        if notify:
            self.filters_requested.emit()

    def _apply_saved_filter_sort(
        self,
        results: list[FileUtilModel],
        filters: Sequence[FilterCriterion],
        sort_context: tuple[bool, str, str, str] | None = None,
        cancellation: QueryCancellation | None = None,
    ) -> list[FileUtilModel]:
        if sort_context is None:
            sort_context = self._get_saved_filter_sort_context()
        db_enabled, folder_sort_option, name, saved_sort_option = sort_context
        if folder_sort_option == "default":
            return results

        sort_option = (
            saved_sort_option
            if folder_sort_option == "filter_sort"
            else folder_sort_option
        )
        if sort_option == "default":
            return results

        if not db_enabled:
            if sort_option in {"a_z", "z_a"}:
                ordered_results = sorted(
                    results,
                    key=lambda folder: (
                        folder.name.casefold(),
                        FileUtils.path_identity(folder.full_path),
                    ),
                    reverse=sort_option == "z_a",
                )
                for index, folder in enumerate(ordered_results):
                    folder.sort_index = index
            else:
                for folder in results:
                    folder.sort_index = None
                self.log_util.warning(
                    f"Saved-filter sort '{sort_option}' requires database metadata; "
                    "using folder path order instead."
                )
            return results

        store = getattr(self.settings.settings_data_model, "filter_store", None)
        matching_sort = sort_option if sort_option != "manual" else "default"
        if cancellation is None:
            matching_videos = self.db_filter.matching_videos(
                filters, sort_option=matching_sort
            )
        else:
            matching_videos = self.db_filter.matching_videos(
                filters,
                sort_option=matching_sort,
                cancellation=cancellation,
            )
        if cancellation is not None:
            cancellation.raise_if_cancelled()
        if sort_option == "manual" and store is not None:
            manual_items = store.get_manual_items(name)
            if cancellation is not None:
                cancellation.raise_if_cancelled()
            manual_order = {
                (
                    FileUtils.path_identity(str(item["media_folder"])),
                    int(item["media_id"]),
                ): index
                for index, item in enumerate(manual_items)
            }
            matching_videos.sort(
                key=lambda item: manual_order.get(
                    (
                        FileUtils.path_identity(str(item["media_folder"])),
                        int(item["media_id"]),
                    ),
                    len(manual_order),
                )
            )

        ranking_started = perf_counter()
        ranks = {
            self.db_filter.path_utils.path_identity(str(video["file_path"])): index
            for index, video in enumerate(matching_videos)
        }
        folder_ranks: dict[str, int] = {}
        for file_path, rank in ranks.items():
            folder_path = self.db_filter.path_utils.parent(file_path)
            while True:
                folder_identity = self.db_filter.path_utils.path_identity(folder_path)
                current_rank = folder_ranks.get(folder_identity)
                if current_rank is None or rank < current_rank:
                    folder_ranks[folder_identity] = rank
                parent_path = self.db_filter.path_utils.parent(folder_path)
                if parent_path == folder_path:
                    break
                folder_path = parent_path

        ranked_folder_count = 0
        for folder in results:
            folder_path = self.db_filter.path_utils.path_identity(folder.full_path)
            folder.sort_index = folder_ranks.get(folder_path)
            ranked_folder_count += folder_path in folder_ranks
        logger.debug(
            "FolderFilters saved-filter folder ranking: videos=%d folders=%d "
            "ranked_folders=%d elapsed_ms=%.3f",
            len(matching_videos),
            len(results),
            ranked_folder_count,
            (perf_counter() - ranking_started) * 1000,
        )
        return results

    def _get_saved_filter_sort_context(
        self, db_enabled: bool | None = None
    ) -> tuple[bool, str, str, str]:
        if db_enabled is None:
            db_enabled = self.settings.settings_data_model.db_enabled()
        index = self.saved_filters_combo.currentIndex()
        name = ""
        if index > 0:
            name = str(
                self.saved_filters_combo.itemData(index)
                or self.saved_filters_combo.itemText(index)
            )
        filter_cfg = next(
            (
                item
                for item in self.settings.settings_data_model.saved_filters
                if item.get("name") == name
            ),
            None,
        )
        return (
            db_enabled,
            self.folder_sort_option,
            name,
            str((filter_cfg or {}).get("sort_option", "default")),
        )

    @staticmethod
    def _sort_option_label(sort_option: str) -> str:
        return {
            "default": "Default",
            "a_z": "A-Z",
            "z_a": "Z-A",
            "last_played": "Last Played",
            "qty_played": "Qty Played",
            "manual": "Manual",
        }.get(sort_option, "Default")

    def set_folder_sort_option(self, sort_option: str) -> None:
        if (
            sort_option
            not in {
                "default",
                "filter_sort",
                "a_z",
                "z_a",
                "last_played",
                "qty_played",
            }
            or sort_option == self.folder_sort_option
        ):
            return
        self.folder_sort_option = sort_option
        self.filters_requested.emit()

    def clear_saved_filter(self) -> None:
        if self.saved_filters_combo.currentIndex() > 0:
            self.saved_filters_combo.setCurrentIndex(0)

    def _show_filter_criteria(self) -> None:
        if self._criteria_popup is None:
            self._build_filter_criteria_popup()
        if self._criteria_popup is None:
            return

        # Refresh the dialog with current filter data
        self._refresh_criteria_dialog()

        pos = self.filter_criteria_button.mapToGlobal(
            self.filter_criteria_button.rect().bottomLeft()
        )
        screen = self.screen()
        if screen is not None:
            available = screen.availableGeometry()
            popup_w = min(520, available.width() - 20)
            popup_h = min(420, available.height() - 20)
            self._criteria_popup.resize(popup_w, popup_h)
            x = min(pos.x(), available.right() - popup_w - 10)
            y = min(pos.y(), available.bottom() - popup_h - 10)
            self._criteria_popup.move(max(x, available.left()), max(y, available.top()))
        else:
            self._criteria_popup.resize(520, 420)
            self._criteria_popup.move(pos)
        self._criteria_popup.show()
        self._criteria_popup.raise_()
        self._criteria_popup.activateWindow()

    def _refresh_criteria_dialog(self) -> None:
        """Update the criteria dialog with the currently selected filter's data."""
        if self._criteria_popup is None:
            return
        index = self.saved_filters_combo.currentIndex()
        filter_name = ""
        filters: list[dict[str, Any]] = []
        sort_option = "default"
        group_id: int | None = None
        is_visible = True
        if index > 0:
            filter_name = str(
                self.saved_filters_combo.itemData(index)
                or self.saved_filters_combo.itemText(index)
            )
            for f in self.settings.settings_data_model.saved_filters:
                if f.get("name") == filter_name:
                    filters = f.get("filters", [])
                    sort_option = str(f.get("sort_option", "default"))
                    group_id = f.get("group_id")
                    is_visible = f.get("is_visible", True)
                    break
        self._criteria_popup.set_filter_data(
            filter_name, filters, sort_option, group_id, is_visible
        )
        # Refresh theme after data change
        self._criteria_popup.apply_theme()

    def _build_filter_criteria_popup(self) -> None:
        # Determine current filter name and criteria
        index = self.saved_filters_combo.currentIndex()
        filter_name = ""
        filters: list[FilterCriterion] = []
        sort_option = "default"
        group_id: int | None = None
        is_visible = True
        if index > 0:
            filter_name = str(
                self.saved_filters_combo.itemData(index)
                or self.saved_filters_combo.itemText(index)
            )
            for f in self.settings.settings_data_model.saved_filters:
                if f.get("name") == filter_name:
                    filters = f.get("filters", [])
                    sort_option = str(f.get("sort_option", "default"))
                    group_id = f.get("group_id")
                    is_visible = f.get("is_visible", True)
                    break

        dialog = FilterCriteriaDialog(
            genres=self.GENRES,
            media_configs=self.settings.settings_data_model.media_configs,
            tags=self.settings.settings_data_model.tags,
            tag_store=getattr(self.settings, "tag_store", None),
            state=self.settings.settings_data_model,
            filter_name=filter_name,
            filters=filters,
            sort_option=sort_option,
            group_id=group_id,
            edit_mode=False,
            readonly=True,
            is_visible=is_visible,
            parent=self.window(),
        )
        # Use Popup window type to match original behavior
        dialog.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.WindowStaysOnTopHint)
        # Wire the dialog's edit_requested signal to emit our edit_filter_requested
        dialog.edit_requested.connect(self.edit_filter_requested.emit)
        self._criteria_popup = dialog

    def apply_filters(
        self,
        selected_folders: list[str] | None = None,
        on_complete: Callable[[list[FileUtilModel]], None] | None = None,
    ) -> None:
        self._filter_request_id += 1
        request_id = self._filter_request_id
        self._cancel_filter_worker()
        if self._active_scan_handle is not None:
            self._active_scan_handle.cancel()
            self._active_scan_handle = None

        # Collect items from all configured roots: explicit selection takes
        # precedence, otherwise gather from all root_folders.
        if selected_folders:
            folder_paths = list(selected_folders)
        else:
            folder_paths = [
                config["path"]
                for config in self.settings.settings_data_model.media_configs
                if config.get("path")
            ]

        filters = deepcopy(self.filter_table.collect_filters())
        filters.extend(deepcopy(self.collect_media_filters()))
        try:
            validate_filter_criteria(filters)
        except FilterCriteriaValidationError as error:
            self.scan_failed.emit(str(error))
            return
        db_enabled = self.settings.settings_data_model.db_enabled()
        sort_context = self._get_saved_filter_sort_context(db_enabled)

        if db_enabled:
            # Use fast vectorized database filtering
            for folder_path in folder_paths:
                self.loading_started.emit([folder_path])

            if not shiboken6.isValid(self) or request_id != self._filter_request_id:
                return
            db_filter = self.db_filter
            sort_filter = self._apply_saved_filter_sort
            worker = DbFilterWorker(
                request_id,
                lambda cancellation: sort_filter(
                    db_filter.filter(
                        filters=filters,
                        selected_folders=folder_paths,
                        cancellation=cancellation,
                    ),
                    filters,
                    sort_context,
                    cancellation,
                ),
            )
            self._active_filter_worker = worker
            self._active_filter_callback = on_complete
            worker.completed.connect(self._on_filter_query_completed)
            worker.failed.connect(self._on_filter_query_failed)
            retain_db_filter_worker(worker)
            worker.start()
            return

        items: list[FileUtilModel] = []

        # Off-GUI-thread final pass: the scan callbacks collect `items`, then the
        # engine's filter/sort work (DuckDB reads and NFO parsing) runs in a
        # worker like the DB-enabled path, keeping the GUI thread responsive.
        def run_scan(index: int):
            if not shiboken6.isValid(self) or request_id != self._filter_request_id:
                return
            if index >= len(folder_paths):
                if not shiboken6.isValid(self) or request_id != self._filter_request_id:
                    return
                worker = DbFilterWorker(
                    request_id,
                    lambda cancellation: self._apply_saved_filter_sort(
                        self._apply_filters_internal(
                            list(items), filters, cancellation
                        ),
                        filters,
                        sort_context,
                        cancellation,
                    ),
                )
                self._active_filter_worker = worker
                self._active_filter_callback = on_complete
                worker.completed.connect(self._on_filter_query_completed)
                worker.failed.connect(self._on_filter_query_failed)
                retain_db_filter_worker(worker)
                worker.start()
                return

            folder_path = folder_paths[index]
            if not folder_path:
                run_scan(index + 1)
                return

            self.loading_started.emit([folder_path])
            if not shiboken6.isValid(self) or request_id != self._filter_request_id:
                return

            scan_handle: FileScanHandle | None = None
            scan_finished = False

            def folder_scanned(path_items: list[FileUtilModel]):
                nonlocal scan_finished
                scan_finished = True
                if self._active_scan_handle is scan_handle:
                    self._active_scan_handle = None
                if not shiboken6.isValid(self) or request_id != self._filter_request_id:
                    return
                items.extend(path_items)
                try:
                    run_scan(index + 1)
                except Exception as error:  # noqa: BLE001 - continuation chain guard
                    if (
                        not shiboken6.isValid(self)
                        or request_id != self._filter_request_id
                    ):
                        return
                    self.log_util.error(
                        self.lang.ui.folder_filter.folder_scan_results_error.format(
                            error=error
                        )
                    )
                    self.scan_failed.emit(str(error))

            def folder_scan_failed(error: FileScanFailure) -> None:
                nonlocal scan_finished
                scan_finished = True
                if self._active_scan_handle is scan_handle:
                    self._active_scan_handle = None
                if not shiboken6.isValid(self) or request_id != self._filter_request_id:
                    return
                self.scan_failed.emit(str(error))

            def folder_scan_cancelled() -> None:
                nonlocal scan_finished
                scan_finished = True
                if self._active_scan_handle is scan_handle:
                    self._active_scan_handle = None

            scan_handle = self.file_util.get_files_from_path_async(
                folder_path,
                on_complete=folder_scanned,
                on_error=folder_scan_failed,
                on_cancelled=folder_scan_cancelled,
            )
            if not scan_finished:
                self._active_scan_handle = scan_handle

        run_scan(0)

    def _cancel_filter_worker(self) -> None:
        worker = self._active_filter_worker
        self._active_filter_worker = None
        self._active_filter_callback = None
        if worker is not None and worker.isRunning():
            worker.cancel()

    def cancel_active_filter_query(self) -> None:
        """Stop the current filter worker before app shutdown."""
        self._filter_request_id += 1
        worker = self._active_filter_worker
        self._cancel_filter_worker()
        if (
            worker is not None
            and worker.isRunning()
            and not worker.wait(FILTER_WORKER_SHUTDOWN_TIMEOUT_MS)
        ):
            error = "Folder filter worker exceeded shutdown timeout"
            logger.error(error)
            raise RuntimeError(error)

    def _on_filter_query_completed(self, request_id: int, result: object) -> None:
        if request_id != self._filter_request_id or not shiboken6.isValid(self):
            return
        self._active_filter_worker = None
        callback = self._active_filter_callback
        self._active_filter_callback = None
        if not isinstance(result, list):
            self._on_filter_query_failed(
                request_id, "Filter query returned invalid results."
            )
            return
        if callback is not None:
            callback(cast(list[FileUtilModel], result))

    def _on_filter_query_failed(self, request_id: int, error: str) -> None:
        if request_id != self._filter_request_id or not shiboken6.isValid(self):
            return
        self._active_filter_worker = None
        self._active_filter_callback = None
        self.scan_failed.emit(error)

    def _apply_filters_internal(
        self,
        items: list[FileUtilModel],
        filters: Sequence[FilterCriterion] | None = None,
        cancellation: QueryCancellation | None = None,
    ) -> list[FileUtilModel]:
        if filters is None:
            filters = self.filter_table.collect_filters()
            filters.extend(self.collect_media_filters())

        return self.folder_nav_filters_filter.apply_filters(
            items=items,
            filters=filters,
            cancellation=cancellation,
        )

    def apply_theme(self) -> None:
        super().apply_theme()
