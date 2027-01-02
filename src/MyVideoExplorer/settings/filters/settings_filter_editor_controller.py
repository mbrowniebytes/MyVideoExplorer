from __future__ import annotations

import logging
from functools import partial
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtWidgets import QMessageBox

from MyVideoExplorer.app.filter_save_payload import FilterSavePayload
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.db.filters.saved_filter import SavedFilterRecord
from MyVideoExplorer.folder_filter.filter_criteria_dialog import FilterCriteriaDialog
from MyVideoExplorer.settings.filters.settings_filter_groups_dialog import (
    SettingsFilterGroupsDialog,
)
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion
from MyVideoExplorer.utils.media.media_constants import DEFAULT_GENRES

if TYPE_CHECKING:
    from MyVideoExplorer.settings.filters.settings_filter_tab import SettingsFilterTab

logger = logging.getLogger(__name__)


class SettingsFilterEditorController:
    """Manage filter group and criteria dialogs and their persistence."""

    def __init__(self, tab: SettingsFilterTab) -> None:
        self.tab = tab

    def on_double_click(self, index: QModelIndex | None = None) -> None:
        tab = self.tab
        table = tab._filter_table_widget
        row = index.row() if index is not None else table.currentRow()
        if row < 0 or row >= len(tab._filtered_filters):
            return
        self.open_edit_dialog(tab._filtered_filters[row])

    def open_edit_dialog(self, filter_cfg: SavedFilterRecord) -> None:
        tab = self.tab
        original_name = str(filter_cfg.get("name", ""))
        store = tab._filter_store()
        dialog = self.make_dialog(
            filter_name=original_name,
            filters=list(filter_cfg.get("filters", [])),
            sort_option=str(filter_cfg.get("sort_option", "default")),
            manual_items=(
                store.get_manual_items(original_name) if store is not None else []
            ),
            edit_mode=True,
            group_id=filter_cfg.get("group_id"),
            is_system=filter_cfg.get("is_system", False),
            is_visible=filter_cfg.get("is_visible", True),
        )
        dialog.saved.connect(partial(self.on_dialog_save, original_name))
        dialog.copy_requested.connect(partial(self.on_dialog_save, ""))
        dialog.deleted.connect(self.on_dialog_delete)
        self.show_dialog(dialog)

    def open_add_filter(self, filters: list[FilterCriterion] | None = None) -> None:
        dialog = self.make_dialog(
            filter_name="", filters=filters or [], edit_mode=False
        )
        dialog.saved.connect(partial(self.on_dialog_save, ""))
        self.show_dialog(dialog)

    def open_groups_dialog(self) -> None:
        tab = self.tab
        popup = SettingsFilterGroupsDialog(
            tab.state, tab.log_util, tab.lang, parent=tab.window()
        )
        popup.open()

    def make_dialog(
        self,
        filter_name: str,
        filters: list[FilterCriterion],
        edit_mode: bool,
        sort_option: str = "default",
        manual_items: list[dict[str, Any]] | None = None,
        group_id: int | None = None,
        is_system: bool = False,
        is_visible: bool = True,
    ) -> FilterCriteriaDialog:
        tab = self.tab
        return FilterCriteriaDialog(
            genres=list(DEFAULT_GENRES),
            media_configs=tab.state.media_configs,
            tags=tab.state.tags,
            tag_store=tab._tag_store,
            state=tab.state,
            filter_name=filter_name,
            filters=filters,
            sort_option=sort_option,
            manual_items=manual_items,
            edit_mode=edit_mode,
            readonly=False,
            group_id=group_id,
            is_system=is_system,
            is_visible=is_visible,
            parent=tab.window(),
        )

    def show_dialog(self, dialog: FilterCriteriaDialog) -> None:
        """Show a modal editor without entering a nested Qt event loop."""
        tab = self.tab
        if tab._active_dialog is not None:
            tab._active_dialog.close()
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(lambda _result: self.on_dialog_finished(dialog))
        tab._active_dialog = dialog

        table = tab._filter_table_widget
        if table is not None:
            parent_window = tab.window()
            parent_geometry = parent_window.frameGeometry()
            screen = tab.screen()
            if screen is not None:
                available = screen.availableGeometry()
                max_width = min(
                    850, parent_geometry.width() - 20, available.width() - 20
                )
                max_height = min(
                    700, parent_geometry.height() - 20, available.height() - 20
                )
                dialog.setMinimumSize(min(600, max_width), min(500, max_height))
                dialog.resize(max_width, max_height)
                table_top = table.mapToGlobal(table.rect().topLeft())
                candidate_x = (
                    table.mapToGlobal(table.rect().bottomRight()).x()
                    - dialog.width()
                    - 10
                )
                x = max(
                    parent_geometry.left() + 10,
                    min(candidate_x, parent_geometry.right() - dialog.width() - 10),
                )
                y = max(
                    parent_geometry.top() + 10,
                    min(table_top.y(), parent_geometry.bottom() - dialog.height() - 10),
                )
                dialog.move(x, y)
        dialog.open()

    def on_dialog_finished(self, dialog: FilterCriteriaDialog) -> None:
        if self.tab._active_dialog is dialog:
            self.tab._active_dialog = None

    def on_dialog_save(self, original_name: str, payload: SignalPayload) -> None:
        save = payload.data
        if not isinstance(save, FilterSavePayload):
            logger.error("Unexpected payload on filter save signal: %r", payload.data)
            return
        QTimer.singleShot(0, partial(self.persist_save, original_name, save))

    def persist_save(self, original_name: str, save: FilterSavePayload) -> None:
        tab = self.tab
        try:
            tab.state.save_filter(
                save.name,
                save.filters,
                original_name=original_name or None,
                sort_option=save.sort_option,
                manual_items=save.manual_items
                if save.sort_option == "manual"
                else None,
                group_id=save.group_id,
                is_visible=save.is_visible,
            )
        except Exception as error:
            logger.exception("Unable to persist filter '%s'", save.name)
            QMessageBox.warning(
                tab,
                tab.lang.ui.filter_criteria.save_failed_title,
                tab.lang.ui.filter_criteria.save_failed.format(error=error),
            )
            self.restore_failed_save_editor(original_name, save)
            return
        tab._refresh_filter_list()
        tab._refresh_one_filter(save.name)

    def restore_failed_save_editor(
        self, original_name: str, save: FilterSavePayload
    ) -> None:
        tab = self.tab
        original_filter = next(
            (
                item
                for item in tab.state.saved_filters
                if item.get("name") == original_name
            ),
            {},
        )
        dialog = self.make_dialog(
            filter_name=original_name or save.name,
            filters=save.filters,
            sort_option=save.sort_option,
            manual_items=save.manual_items,
            edit_mode=bool(original_name),
            group_id=save.group_id,
            is_system=bool(original_filter.get("is_system", False)),
            is_visible=save.is_visible,
        )
        if dialog._name_edit is not None:
            dialog._name_edit.setText(save.name)
        dialog.saved.connect(partial(self.on_dialog_save, original_name))
        dialog.copy_requested.connect(partial(self.on_dialog_save, ""))
        if original_name:
            dialog.deleted.connect(self.on_dialog_delete)
        self.show_dialog(dialog)

    def on_dialog_delete(self, name: str) -> None:
        self.request_delete(name)

    def request_delete(self, name: str) -> None:
        tab = self.tab
        if not name:
            return
        filter_cfg = next(
            (item for item in tab.state.saved_filters if item.get("name") == name),
            None,
        )
        count = tab._display_count(filter_cfg) if filter_cfg else None
        if count is not None and int(count) > 10:
            answer = QMessageBox.question(
                tab,
                tab.lang.ui.settings.filter.delete_filter_title,
                tab.lang.ui.settings.filter.delete_filter_msg.format(
                    name=name, count=count
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        QTimer.singleShot(0, partial(self.persist_delete, name))

    def persist_delete(self, name: str) -> None:
        self.tab.state.delete_filter(name)
        self.tab._refresh_filter_list()
