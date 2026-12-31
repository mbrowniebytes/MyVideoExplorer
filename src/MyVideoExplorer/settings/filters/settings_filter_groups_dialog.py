from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton
from MyVideoExplorer.widgets.labels.name_widget import NameWidget


class SettingsFilterGroupsDialog(QDialog):
    """Dialog for managing filter groups: rename, delete, and view filter counts."""

    COL_EDIT = 0
    COL_NAME = 1
    COL_QTY = 2
    COL_DELETE = 3
    COLUMN_COUNT = 4

    def __init__(
        self,
        state: SettingsState,
        log_util: LogUtil,
        lang: LangEn,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.log_util = log_util
        self.lang = lang
        self.setWindowTitle(self.lang.ui.settings.filter_groups.window_title)
        self.setStyleSheet(APP_THEME.container_qss())
        self.resize(500, 350)
        self.setMinimumSize(400, 250)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowCloseButtonHint)

        self._table: QTableWidget
        self._editing_row: int | None = None
        self._editing_group_id: int | None = None

        self._build_ui()
        self._refresh_list()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Header
        header_layout = QHBoxLayout()
        title_label = QLabel(self.lang.ui.settings.filter_groups.title, self)
        title_label.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size))
        header_layout.addWidget(title_label)
        header_layout.addStretch(1)
        layout.addLayout(header_layout)

        # Table
        self._table = QTableWidget(self)
        self._table.setColumnCount(self.COLUMN_COUNT)
        self._table.setHorizontalHeaderLabels(
            [
                "",
                self.lang.ui.settings.filter_groups.name_header,
                self.lang.ui.settings.filter_groups.filters_header,
                "",
            ]
        )
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setAlternatingRowColors(True)
        self._table.setStyleSheet(APP_THEME.table_qss())

        header = self._table.horizontalHeader()
        header.setMinimumSectionSize(32)
        header.setSectionResizeMode(self.COL_EDIT, header.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_NAME, header.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_QTY, header.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_DELETE, header.ResizeMode.Fixed)
        self._table.setColumnWidth(self.COL_EDIT, 32)
        self._table.setColumnWidth(self.COL_DELETE, 36)

        self._table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self._table, 1)

        # Footer
        footer_layout = QHBoxLayout()
        add_group_btn = ActionButton(
            self,
            icon_name="fa6s.circle-plus",
            tooltip=self.lang.ui.settings.filter_groups.add_group_tooltip,
        )
        add_group_btn.clicked.connect(self._on_add_group)
        footer_layout.addWidget(add_group_btn)
        footer_layout.addStretch(1)
        close_btn = ActionButton(
            self,
            icon_name="fa6s.xmark",
            tooltip=self.lang.ui.settings.filter_groups.close_tooltip,
        )
        close_btn.clicked.connect(self.accept)
        footer_layout.addWidget(close_btn)
        layout.addLayout(footer_layout)

    def _refresh_list(self) -> None:
        table = self._table

        # Cancel any active inline edit
        if self._editing_row is not None:
            self._commit_inline_edit()

        table.setRowCount(0)
        try:
            groups = self.state.list_filter_groups()
        except Exception as e:  # noqa: BLE001 - UI must survive DB failures
            self.log_util.error(f"Failed to load filter groups: {e}")
            return

        if not groups:
            table.setRowCount(1)
            placeholder = QTableWidgetItem(
                self.lang.ui.settings.filter_groups.no_groups
            )
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            placeholder.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(0, 0, placeholder)
            table.setSpan(0, 0, 1, self.COLUMN_COUNT)
            return

        cell_font = QFont(APP_THEME.font_family, APP_THEME.font_size - 4)
        table.setRowCount(len(groups))
        for row_idx, grp in enumerate(groups):
            group_id = grp["group_id"]
            name = grp["name"]
            is_system = grp["is_system"]
            filter_count = grp["filter_count"]

            # Edit button (hidden for system groups)
            if not is_system:
                edit_btn = ActionButton(
                    table,
                    icon_name="fa6s.pen-to-square",
                    tooltip=self.lang.ui.settings.filter_groups.rename_tooltip.format(
                        name=name
                    ),
                )
                edit_btn.setIconSize(QSize(14, 14))
                edit_btn.clicked.connect(
                    lambda checked=False, r=row_idx: self._start_inline_edit(r)
                )
                table.setCellWidget(row_idx, self.COL_EDIT, edit_btn)

            # Name cell
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.ItemDataRole.UserRole, int(group_id))
            name_item.setData(Qt.ItemDataRole.UserRole + 1, bool(is_system))
            name_item.setFont(cell_font)
            if is_system:
                name_item.setForeground(QColor(APP_THEME.config.color_text_muted))
                name_item.setToolTip(
                    f"{name} ({self.lang.ui.settings.filter_groups.system})"
                )
            table.setItem(row_idx, self.COL_NAME, name_item)

            # Qty cell
            qty_item = QTableWidgetItem(str(filter_count))
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            qty_item.setFont(cell_font)
            table.setItem(row_idx, self.COL_QTY, qty_item)

            # Delete button (hidden for system groups)
            if not is_system:
                del_btn = DelayedDeleteButton(table, icon_name="fa6s.trash-can")
                del_btn.setIconSize(QSize(14, 14))
                del_btn.setToolTip(
                    self.lang.ui.settings.filter_groups.delete_group_tooltip.format(
                        name=name
                    )
                )
                del_btn.clicked.connect(
                    lambda checked=False, gid=group_id: self._delete_group(gid)
                )
                table.setCellWidget(row_idx, self.COL_DELETE, del_btn)

    def _on_add_group(self) -> None:
        """Open a prompt to create a new filter group."""
        # Use a simple inline approach: add a new row with an edit widget
        table = self._table
        if table is None:
            return

        # Create a dialog-like input using a QLineEdit in a temporary widget
        input_widget = QWidget(self)
        input_layout = QHBoxLayout(input_widget)
        input_layout.setContentsMargins(12, 8, 12, 8)
        input_layout.setSpacing(8)

        name_label = QLabel(self.lang.ui.settings.filter_groups.new_group, self)
        name_label.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size))
        input_layout.addWidget(name_label)

        name_edit = NameWidget(self)
        name_edit.setPlaceholderText(
            self.lang.ui.settings.filter_groups.enter_group_name
        )
        input_layout.addWidget(name_edit, 1)

        ok_btn = ActionButton(
            self,
            icon_name="fa6s.check",
            tooltip=self.lang.ui.settings.filter_groups.create_tooltip,
        )
        ok_btn.setIconSize(QSize(14, 14))
        input_layout.addWidget(ok_btn)

        cancel_btn = ActionButton(
            self,
            icon_name="fa6s.xmark",
            tooltip=self.lang.ui.settings.filter_groups.cancel_tooltip,
        )
        cancel_btn.setIconSize(QSize(14, 14))
        input_layout.addWidget(cancel_btn)

        # Replace footer temporarily
        self._show_add_group_input(name_edit, ok_btn, cancel_btn)

    def _show_add_group_input(
        self, name_edit: NameWidget, ok_btn: ActionButton, cancel_btn: ActionButton
    ) -> None:
        """Show the add group input in the footer area."""
        # Find the footer layout (last layout in the main layout)
        main_layout = self.layout()
        if main_layout is None:
            return

        # Remove the footer and replace with input
        footer_item = main_layout.takeAt(main_layout.count() - 1)
        if footer_item is not None:
            footer_layout_obj = footer_item.layout()
            if footer_layout_obj is not None:
                footer_layout_obj.deleteLater()

        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(12, 0, 12, 0)
        name_label = QLabel(self.lang.ui.settings.filter_groups.new_group, self)
        name_label.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size))
        footer_layout.addWidget(name_label)
        footer_layout.addWidget(name_edit, 1)
        footer_layout.addWidget(ok_btn)
        footer_layout.addWidget(cancel_btn)
        if isinstance(main_layout, QVBoxLayout):
            main_layout.addLayout(footer_layout)

        def on_create() -> None:
            new_name = name_edit.text().strip()
            if not new_name:
                name_edit.set_validation_error()
                name_edit.setFocus()
                QMessageBox.warning(
                    self,
                    self.lang.ui.settings.filter_groups.invalid_name,
                    self.lang.ui.settings.filter_groups.invalid_name_msg,
                )
                return
            try:
                self.state.create_filter_group(new_name)
                self._refresh_list()
            except ValueError as e:
                name_edit.set_validation_error(str(e))
                QMessageBox.warning(
                    self, self.lang.ui.settings.filter_groups.create_failed, str(e)
                )
            except Exception as e:  # noqa: BLE001 - surface failure to user in UI
                self.log_util.error(f"Failed to create group: {e}")
                QMessageBox.critical(self, "Error", str(e))
            self._restore_footer()

        def on_cancel() -> None:
            self._restore_footer()

        ok_btn.clicked.disconnect()
        cancel_btn.clicked.disconnect()
        ok_btn.clicked.connect(on_create)
        cancel_btn.clicked.connect(on_cancel)
        name_edit.returnPressed.connect(on_create)
        name_edit.setFocus()

    def _restore_footer(self) -> None:
        """Restore the original footer with Add Group and Close buttons."""
        main_layout = self.layout()
        if main_layout is None:
            return

        # Remove the last layout (input footer)
        footer_item = main_layout.takeAt(main_layout.count() - 1)
        if footer_item is not None:
            footer_layout_obj = footer_item.layout()
            if footer_layout_obj is not None:
                footer_layout_obj.deleteLater()

        # Re-add the original footer
        footer_layout = QHBoxLayout()
        add_group_btn = ActionButton(
            self,
            icon_name="fa6s.circle-plus",
            tooltip=self.lang.ui.settings.filter_groups.add_group_tooltip,
        )
        add_group_btn.clicked.connect(self._on_add_group)
        footer_layout.addWidget(add_group_btn)
        footer_layout.addStretch(1)
        close_btn = ActionButton(
            self,
            icon_name="fa6s.xmark",
            tooltip=self.lang.ui.settings.filter_groups.close_tooltip,
        )
        close_btn.clicked.connect(self.accept)
        footer_layout.addWidget(close_btn)
        if isinstance(main_layout, QVBoxLayout):
            main_layout.addLayout(footer_layout)

    def _on_double_click(self, index) -> None:
        table = self._table
        if table is None:
            return
        row = index.row()
        col = index.column()
        if col == self.COL_NAME:
            name_item = table.item(row, self.COL_NAME)
            if name_item is None or name_item.data(Qt.ItemDataRole.UserRole + 1):
                pass
            self._start_inline_edit(row)

    def _start_inline_edit(self, row: int) -> None:
        table = self._table
        if table is None:
            return

        # Cancel any previous edit
        if self._editing_row is not None:
            self._commit_inline_edit()

        name_item = table.item(row, self.COL_NAME)
        if (
            name_item is None
            or name_item.data(Qt.ItemDataRole.UserRole + 1)
            or name_item.data(Qt.ItemDataRole.UserRole) is None
        ):
            return
        current_name = name_item.text()
        self._editing_group_id = int(name_item.data(Qt.ItemDataRole.UserRole))

        # Create inline edit widget
        edit_widget = QWidget(table)
        edit_layout = QHBoxLayout(edit_widget)
        edit_layout.setContentsMargins(2, 0, 2, 0)
        edit_layout.setSpacing(4)

        line_edit = NameWidget(edit_widget)
        line_edit.setText(current_name)
        line_edit.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 4))
        line_edit.returnPressed.connect(lambda: self._commit_inline_edit())

        save_btn = ActionButton(
            edit_widget,
            icon_name="fa6s.check",
            tooltip=self.lang.ui.settings.filter_groups.save_tooltip,
        )
        save_btn.setIconSize(QSize(12, 12))
        save_btn.clicked.connect(lambda: self._commit_inline_edit())

        cancel_btn = ActionButton(
            edit_widget,
            icon_name="fa6s.xmark",
            tooltip=self.lang.ui.filter_criteria.cancel_tooltip,
        )
        cancel_btn.setIconSize(QSize(12, 12))
        cancel_btn.clicked.connect(lambda: self._cancel_inline_edit())

        edit_layout.addWidget(line_edit, 1)
        edit_layout.addWidget(save_btn)
        edit_layout.addWidget(cancel_btn)

        table.setCellWidget(row, self.COL_NAME, edit_widget)
        self._editing_row = row

        QTimer.singleShot(50, line_edit.setFocus)
        QTimer.singleShot(50, line_edit.selectAll)

    def _commit_inline_edit(self) -> None:
        table = self._table
        row = self._editing_row
        if table is None or row is None:
            return

        widget = table.cellWidget(row, self.COL_NAME)
        if widget is None:
            self._editing_row = None
            self._editing_group_id = None
            return

        # Get the line edit from the widget
        line_edit = widget.findChild(QLineEdit)

        if line_edit is None:
            self._editing_row = None
            self._editing_group_id = None
            self._refresh_list()
            return

        new_name = line_edit.text().strip()
        if not new_name:
            if isinstance(line_edit, NameWidget):
                line_edit.set_validation_error()
                line_edit.setFocus()
            QMessageBox.warning(
                self,
                self.lang.ui.settings.filter_groups.invalid_name,
                self.lang.ui.settings.filter_groups.invalid_name_msg,
            )
            return

        group_id = self._editing_group_id
        if group_id is None:
            self._editing_row = None
            self._refresh_list()
            return
        groups = self.state.list_filter_groups()
        grp = next(
            (group for group in groups if int(group["group_id"]) == group_id), None
        )
        if grp is not None:
            old_name = grp["name"]
            if new_name.casefold() == old_name.casefold():
                # No change
                self._editing_row = None
                self._editing_group_id = None
                self._refresh_list()
                return

            try:
                self.state.rename_filter_group(group_id, new_name)
                self._editing_row = None
                self._editing_group_id = None
                self._refresh_list()
            except ValueError as e:
                if isinstance(line_edit, NameWidget):
                    line_edit.set_validation_error(str(e))
                QMessageBox.warning(
                    self, self.lang.ui.settings.filter_groups.rename_failed, str(e)
                )
            except Exception as e:  # noqa: BLE001 - surface failure to user in UI
                self.log_util.error(f"Failed to rename group: {e}")
                QMessageBox.critical(self, "Error", str(e))
        else:
            self._editing_row = None
            self._editing_group_id = None
            self._refresh_list()

    def _cancel_inline_edit(self) -> None:
        self._editing_row = None
        self._editing_group_id = None
        self._refresh_list()

    def _delete_group(self, group_id: int) -> None:
        try:
            self.state.delete_filter_group(group_id)
            self._refresh_list()
        except ValueError as e:
            QMessageBox.warning(
                self, self.lang.ui.settings.filter_groups.delete_failed, str(e)
            )
        except Exception as e:  # noqa: BLE001 - surface failure to user in UI
            self.log_util.error(f"Failed to delete group: {e}")
            QMessageBox.critical(self, "Error", str(e))

    def apply_theme(self) -> None:
        APP_THEME.refresh_theme(self)
        self._refresh_list()
