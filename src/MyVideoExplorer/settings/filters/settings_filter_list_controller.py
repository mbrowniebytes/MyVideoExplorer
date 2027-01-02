from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING

import duckdb
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QWidget,
)

from MyVideoExplorer.db.filters.saved_filter import SavedFilterRecord
from MyVideoExplorer.tag_cloud.tag_picker_dialog import TagPickerDialog
from MyVideoExplorer.tag_cloud.tag_util import get_contrast_text_color
from MyVideoExplorer.theme.theme import APP_THEME

if TYPE_CHECKING:
    from MyVideoExplorer.settings.filters.settings_filter_tab import SettingsFilterTab

logger = logging.getLogger(__name__)


class SettingsFilterListController:
    """Own search, grouping, sorting, and presentation for saved filters."""

    def __init__(self, tab: SettingsFilterTab) -> None:
        self.tab = tab

    def on_search_changed(self) -> None:
        tab = self.tab
        tab._search_text = tab._search_edit.text().strip().lower()
        tab._search_type = str(tab._criteria_combo.currentData() or "")
        group_data = tab._group_combo.currentData()
        if group_data == "" or group_data is None:
            tab._search_group = None
        elif group_data == "__edited_recently__":
            tab._search_group = "__edited_recently__"
        else:
            tab._search_group = int(group_data)
        self.refresh_filter_list()

    def populate_group_filter(self) -> None:
        """Populate the group selector while preserving its special items."""
        tab = self.tab
        combo = tab._group_combo
        combo.blockSignals(True)
        while combo.count() > 2:
            combo.removeItem(2)
        try:
            groups = tab.state.list_filter_groups()
            for group in groups:
                if group.get("name") == tab.lang.ui.settings.filter.edited_recently:
                    continue
                combo.addItem(group["name"], userData=group["group_id"])
        except duckdb.Error:
            logger.warning("Could not list filter groups", exc_info=True)
        combo.blockSignals(False)

    def on_sort_changed(self, column: int, order: Qt.SortOrder) -> None:
        tab = self.tab
        if column not in (
            tab.COL_NAME,
            tab.COL_GROUP,
            tab.COL_COUNT,
            tab.COL_CRITERIA_COUNT,
        ):
            header = tab._filter_table_widget.horizontalHeader()
            header.setSortIndicator(tab._sort_column, tab._sort_order)
            return
        tab._sort_column = column
        tab._sort_order = order
        self.refresh_filter_list()

    def clear_tag_filter(self) -> None:
        self.tab._search_tags = []
        self.update_tag_filter_label()
        self.refresh_filter_list()

    def update_tag_filter_label(self) -> None:
        self.build_tag_chips()
        self.tab._clear_tag_btn.setVisible(bool(self.tab._search_tags))

    def tag_color(self, tag: str) -> str:
        tab = self.tab
        if tab._tag_store is not None:
            catalog = tab._tag_store.list_tags()
            for item in catalog:
                if (
                    isinstance(item, dict)
                    and item.get("tag", "").casefold() == tag.casefold()
                ):
                    color = item.get("color")
                    if color:
                        return color
        return "#6c8cbf"

    def build_tag_chips(self) -> None:
        layout = self.tab._tag_filter_layout
        while layout.count():
            item = layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

        for tag in self.tab._search_tags:
            layout.addWidget(self.make_tag_chip(tag))

    def make_tag_chip(self, tag: str) -> QWidget:
        tab = self.tab
        color = self.tag_color(tag)
        text_color = get_contrast_text_color(color)

        chip = QWidget(tab)
        layout = QHBoxLayout(chip)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(4)

        label = QToolButton(chip)
        label.setText(tag)
        label.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        label.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 4))
        label.setStyleSheet(
            APP_THEME.colored_button_qss(color, radius=5, padding="2px 4px")
        )
        layout.addWidget(label)

        remove_button = QToolButton(chip)
        remove_button.setText("×")
        remove_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        remove_button.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 2))
        remove_button.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_button.setStyleSheet(APP_THEME.colored_button_remove_qss(text_color))
        remove_button.clicked.connect(
            lambda checked=False, selected_tag=tag: self.remove_tag(selected_tag)
        )
        layout.addWidget(remove_button)
        return chip

    def remove_tag(self, tag: str) -> None:
        self.tab._search_tags = [
            selected_tag
            for selected_tag in self.tab._search_tags
            if selected_tag.casefold() != tag.casefold()
        ]
        self.update_tag_filter_label()
        self.refresh_filter_list()

    def on_tag_filter_clicked(self) -> None:
        tab = self.tab
        if tab._tag_store is None:
            return
        popup = TagPickerDialog(tab.window(), allow_create=False, allow_delete=False)
        catalog_tags = tab._tag_store.list_tags()
        tag_colors = {
            item["tag"].casefold(): item.get("color", "#808080")
            for item in catalog_tags
            if isinstance(item, dict) and "tag" in item
        }
        counts = tab._tag_store.get_tag_counts()
        popup.set_data(list(tab._search_tags), tag_colors, catalog_tags, counts)

        def on_tag_selected(tag: str) -> None:
            if tag and tag.casefold() not in {
                selected_tag.casefold() for selected_tag in tab._search_tags
            }:
                tab._search_tags.append(tag)
            popup.close()
            self.update_tag_filter_label()
            self.refresh_filter_list()

        popup.tag_selected.connect(on_tag_selected)
        popup.tag_created.connect(on_tag_selected)

        anchor = tab._tag_btn
        pos = anchor.mapToGlobal(anchor.rect().bottomRight())
        screen = anchor.screen()
        if screen is not None:
            available = screen.availableGeometry()
            popup_w = min(max(520, popup.sizeHint().width()), available.width() - 20)
            popup_h = min(max(420, popup.sizeHint().height()), available.height() - 20)
            popup.resize(popup_w, popup_h)
            x = pos.x() - popup.width()
            y = pos.y() + 10
            x = max(x, available.left())
            x = min(x, available.right() - popup.width() - 10)
            y = max(y, available.top())
            y = min(y, available.bottom() - popup.height() - 10)
            popup.move(x, y)
        else:
            popup.resize(520, 420)
            popup.move(pos)
        popup.show()

    def matches_search(self, filter_cfg: SavedFilterRecord) -> bool:
        tab = self.tab
        name = filter_cfg.get("name", "").lower()
        filters = filter_cfg.get("filters", [])

        if tab._search_text and tab._search_text not in name:
            return False

        if tab._search_type:
            types_in_filter = {item.get("filter", "").casefold() for item in filters}
            if tab._search_type.casefold() not in types_in_filter:
                return False

        if tab._search_group is not None:
            filter_group_id = filter_cfg.get("group_id")
            if tab._search_group == "__edited_recently__":
                last_modified = filter_cfg.get("last_modified")
                if last_modified is None:
                    return False
                cutoff = datetime.now(UTC) - timedelta(days=7)
                if isinstance(last_modified, str):
                    try:
                        last_modified = datetime.fromisoformat(last_modified)
                    except ValueError, AttributeError:
                        return False
                if last_modified.tzinfo is None:
                    last_modified = last_modified.replace(tzinfo=UTC)
                if last_modified < cutoff:
                    return False
            elif filter_group_id != tab._search_group:
                return False

        if tab._search_tags:
            tag_values_in_filter: set[str] = set()
            for item in filters:
                if item.get("filter", "").casefold() == "tag":
                    value = item.get("value", "")
                    for tag in value.split(","):
                        tag_values_in_filter.add(tag.strip().casefold())
            search_tag_set = {tag.casefold() for tag in tab._search_tags}
            if not search_tag_set.intersection(tag_values_in_filter):
                return False

        return True

    def refresh_filter_list(self) -> None:
        tab = self.tab
        table = tab._filter_table_widget
        table.setRowCount(0)
        table.clearSpans()

        saved = tab.state.saved_filters
        if not saved:
            self.show_placeholder(table, tab.lang.ui.settings.filter.no_saved_filters)
            return

        filtered = [
            filter_cfg for filter_cfg in saved if self.matches_search(filter_cfg)
        ]
        if not filtered:
            self.show_placeholder(table, tab.lang.ui.settings.filter.no_match)
            return

        if tab._sort_column == tab.COL_NAME:
            filtered.sort(
                key=lambda filter_cfg: filter_cfg.get("name", "").lower(),
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )
        elif tab._sort_column == tab.COL_GROUP:
            filtered.sort(
                key=lambda filter_cfg: (
                    filter_cfg.get("group_name") or "(None)"
                ).lower(),
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )
        elif tab._sort_column == tab.COL_COUNT:
            filtered.sort(
                key=self.sort_count_key,
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )
        elif tab._sort_column == tab.COL_CRITERIA_COUNT:
            filtered.sort(
                key=self.criteria_count_key,
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )

        cell_font = QFont(APP_THEME.font_family, APP_THEME.font_size - 4)
        table.setRowCount(len(filtered))
        for row_idx, filter_cfg in enumerate(filtered):
            name = filter_cfg.get("name", "")
            filters = filter_cfg.get("filters", [])
            criteria_count = len(filters)
            criteria_types = sorted({item.get("filter", "") for item in filters})
            types_str = ", ".join(criteria_types) if criteria_types else "-"
            is_system = filter_cfg.get("is_system", False)

            table.setCellWidget(
                row_idx,
                tab.COL_EDIT,
                tab._make_row_button(
                    "fa6s.pen-to-square",
                    tab.lang.ui.settings.filter.edit_filter.format(name=name),
                    partial(tab.open_edit_dialog, filter_cfg),
                ),
            )

            match_count = self.display_count(filter_cfg)
            count_item = QTableWidgetItem(
                str(match_count) if match_count is not None else "-"
            )
            count_item.setData(
                Qt.ItemDataRole.UserRole,
                int(match_count) if match_count is not None else -1,
            )
            count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            count_item.setFont(cell_font)
            table.setItem(row_idx, tab.COL_COUNT, count_item)

            refresh_button = tab._make_row_button(
                "fa6s.arrows-rotate",
                f"Refresh filter '{name}'",
                partial(tab._refresh_one_filter, name),
            )
            if tab._active_refresh_worker is not None:
                refresh_button.setEnabled(False)
                if tab._busy_filter_name == name:
                    refresh_button.setIcon(
                        APP_THEME.icon("fa6s.spinner", color=APP_THEME.text_color)
                    )
                    refresh_button.setToolTip(f"Refreshing filter '{name}'")
            table.setCellWidget(row_idx, tab.COL_REFRESH, refresh_button)

            name_item = QTableWidgetItem(name)
            name_item.setToolTip(name)
            if is_system:
                name_item.setIcon(
                    APP_THEME.icon("fa6s.lock", color=APP_THEME.config.color_text_muted)
                )
                name_item.setToolTip(f"{name}\n(System filter)")
            elif filter_cfg.get("sort_option") == "manual" and filter_cfg.get(
                "needs_rebuild"
            ):
                name_item.setIcon(
                    APP_THEME.icon(
                        "fa6s.triangle-exclamation",
                        color=APP_THEME.config.color_text_muted,
                    )
                )
                name_item.setToolTip(
                    f"{name}\n{tab.lang.ui.settings.filter.manual_needs_refresh}"
                )
            name_item.setFont(cell_font)
            table.setItem(row_idx, tab.COL_NAME, name_item)

            group_name = (
                filter_cfg.get("group_name") or tab.lang.ui.settings.filter.none_group
            )
            group_item = QTableWidgetItem(str(group_name))
            group_item.setToolTip(str(group_name))
            group_item.setFont(cell_font)
            table.setItem(row_idx, tab.COL_GROUP, group_item)

            criteria_count_item = QTableWidgetItem(str(criteria_count))
            criteria_count_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            criteria_count_item.setFont(cell_font)
            table.setItem(row_idx, tab.COL_CRITERIA_COUNT, criteria_count_item)

            types_item = QTableWidgetItem(types_str)
            types_item.setToolTip(types_str)
            types_item.setFont(cell_font)
            table.setItem(row_idx, tab.COL_TYPES, types_item)

            table.setCellWidget(
                row_idx,
                tab.COL_DELETE,
                tab._make_row_button(
                    "fa6s.trash-can",
                    tab.lang.ui.settings.filter.delete_filter.format(name=name),
                    partial(tab._request_delete, name),
                ),
            )

        tab._filtered_filters = filtered

    def display_count(self, filter_cfg: SavedFilterRecord) -> int | None:
        tab = self.tab
        store = tab._filter_store()
        if store is None:
            count = filter_cfg.get("total_count")
            return int(count) if count is not None else None
        return store.get_display_count(
            str(filter_cfg.get("name", "")),
            getattr(tab.state, "selected_media_folders", []),
        )

    def sort_count_key(self, filter_cfg: SavedFilterRecord) -> tuple[bool, int]:
        count = self.display_count(filter_cfg)
        return count is not None, count or 0

    @staticmethod
    def criteria_count_key(filter_cfg: SavedFilterRecord) -> int:
        return len(filter_cfg.get("filters", []))

    def ordered_saved_filters(self) -> list[SavedFilterRecord]:
        tab = self.tab
        filters = list(tab.state.saved_filters)
        if tab._sort_column == tab.COL_NAME:
            filters.sort(
                key=lambda item: str(item.get("name", "")).casefold(),
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )
        elif tab._sort_column == tab.COL_GROUP:
            filters.sort(
                key=lambda item: (item.get("group_name") or "(None)").casefold(),
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )
        elif tab._sort_column == tab.COL_COUNT:
            filters.sort(
                key=self.sort_count_key,
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )
        elif tab._sort_column == tab.COL_CRITERIA_COUNT:
            filters.sort(
                key=self.criteria_count_key,
                reverse=tab._sort_order == Qt.SortOrder.DescendingOrder,
            )
        return filters

    def show_placeholder(self, table: QTableWidget, text: str) -> None:
        tab = self.tab
        tab._filtered_filters = []
        table.setRowCount(1)
        placeholder = QTableWidgetItem(text)
        placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
        placeholder.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 4))
        table.setItem(0, 0, placeholder)
        table.setSpan(0, 0, 1, tab.COLUMN_COUNT)
