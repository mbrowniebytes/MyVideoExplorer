from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QColorDialog,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.models.tag_item import TagStateProtocol
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.tag_cloud.tag_button import TagButton
from MyVideoExplorer.tag_cloud.tag_cloud_widget import (
    TagCloudWidget,
    connect_tag_cloud_sort_mode_changed,
    get_tag_cloud_sort_mode,
    set_tag_cloud_sort_mode,
)
from MyVideoExplorer.tag_cloud.tag_picker_dialog import TagPickerDialog
from MyVideoExplorer.tag_cloud.tag_util import (
    validate_tag_name,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox
from MyVideoExplorer.widgets.layouts.flow_layout import FlowLayout

__all__ = ["QColorDialog", "TagCloudMedia", "TagPickerDialog", "TagStateProtocol"]


class TagCloudMedia(QWidget):
    tag_added = Signal(str)
    tag_removed = Signal(str)
    tag_clicked = Signal(str)

    def __init__(
        self,
        state: TagStateProtocol | None = None,
        tag_store: DbTags | None = None,
        parent: QWidget | None = None,
        *,
        lang: LangEn | None = None,
    ) -> None:
        super().__init__(parent)
        self.lang = lang or LangEn()
        self.state = state
        self.tag_store = tag_store
        self._tags: list[str] = []
        self._popup: TagPickerDialog | None = None
        self._tag_colors: dict[str, str] = {}
        self._catalog_tags: list[dict[str, Any]] = []
        self._tag_counts: dict[str, int] = {}
        self._suspend_catalog_refresh = 0
        self._count_refresh_timer = QTimer(self)
        self._count_refresh_timer.setSingleShot(True)
        self._count_refresh_timer.timeout.connect(self._flush_count_refresh)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        self.title_label = QLabel(self.lang.ui.tag_cloud.media_tags_title, self)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.sort_combo = SelectComboBox(self)
        self.sort_combo.addItem(
            self.lang.ui.tag_cloud.sort_by_name, TagCloudWidget.SORT_NAME
        )
        self.sort_combo.addItem(
            self.lang.ui.tag_cloud.sort_by_quantity, TagCloudWidget.SORT_QUANTITY
        )
        self.sort_combo.setCurrentIndex(
            self.sort_combo.findData(get_tag_cloud_sort_mode())
        )
        self.sort_combo.setToolTip(self.lang.ui.tag_cloud.sort_tags_tooltip)
        self.sort_combo.currentIndexChanged.connect(self._on_media_sort_changed)
        connect_tag_cloud_sort_mode_changed(self._on_global_sort_mode_changed)
        self.add_button = ActionButton(
            self, icon_name="fa6s.tag", tooltip=self.lang.ui.tag_cloud.add_tag
        )
        self.add_button.setObjectName("add_media_tag")
        self.add_button.setAccessibleName(
            self.lang.ui.tag_cloud.add_tag_accessible_name
        )
        self.add_button.clicked.connect(self._show_tag_cloud)

        self.tags_container = QWidget(self)
        self.tags_layout = QVBoxLayout(self.tags_container)
        self.tags_layout.setContentsMargins(0, 0, 0, 0)
        self.tags_layout.setSpacing(2)

        self.header_layout = QHBoxLayout()
        self.header_layout.addStretch()
        self.header_layout.addWidget(self.title_label)
        self.header_layout.addWidget(self.sort_combo)
        self.header_layout.addWidget(self.add_button)
        layout.addLayout(self.header_layout)
        layout.addWidget(self.tags_container)
        self._reload_catalog_snapshot()
        self._render_assigned_tags(
            self.tags_layout, self.tags_container, vertical_rows=True
        )

        if self.state is not None:
            self.state.tags_changed.connect(self._on_catalog_changed)
            self.state.tag_counts_changed.connect(self._refresh_counts)
        self.set_enabled(False)

    @property
    def _cloud(self) -> TagCloudWidget | None:
        return self._popup.cloud if self._popup is not None else None

    @property
    def _new_tag_edit(self) -> QLineEdit | None:
        return self.new_tag_edit

    @property
    def new_tag_edit(self) -> QLineEdit | None:
        return self._popup.new_tag_edit if self._popup is not None else None

    @property
    def _popup_assigned_layout(self) -> FlowLayout | None:
        return self._popup.assigned_layout if self._popup is not None else None

    @property
    def tags(self) -> list[str]:
        return list(self._tags)

    def set_tags(self, tags: list[str] | None) -> None:
        self._count_refresh_timer.stop()
        self._tags = list(tags or [])
        self._tag_colors = {
            item["tag"].casefold(): item.get("color", "#808080")
            for item in self._catalog_tags
        }
        self._render_presentations()

    def _render_presentations(self) -> None:
        self._clear_layout(self.tags_layout)
        self._render_assigned_tags(
            self.tags_layout, self.tags_container, vertical_rows=True
        )
        self._sync_popup_data()

    def set_enabled(self, enabled: bool) -> None:
        self.add_button.setEnabled(enabled)
        if not enabled and self._popup is not None:
            self._popup.hide()

    def apply_theme(self) -> None:
        self.setStyleSheet(APP_THEME.container_qss())
        if self._popup is not None:
            self._popup.setStyleSheet(APP_THEME.container_qss())

    def _show_tag_cloud(self) -> None:
        if self.tag_store is None:
            return
        if self._popup is None:
            self._build_popup()
        self._sync_popup_data()
        assert self._popup is not None
        self._popup.adjustSize()
        screen = self.screen()
        if screen is not None:
            available = screen.availableGeometry()
            self._popup.resize(
                min(max(500, self._popup.sizeHint().width()), available.width()),
                min(max(420, self._popup.sizeHint().height()), available.height()),
            )
        center_widget = self._media_container()
        if center_widget is not None:
            center = center_widget.rect().center()
            center = center_widget.mapToGlobal(center)
        elif screen is not None:
            center = screen.availableGeometry().center()
        else:
            center = self.mapToGlobal(self.rect().center())
        self._popup.move(
            center.x() - self._popup.width() // 2,
            center.y() - self._popup.height() // 2,
        )
        self._popup.setWindowModality(Qt.WindowModality.NonModal)
        self._popup.show()
        self._popup.raise_()
        self._popup.activateWindow()

    def _build_popup(self) -> None:
        owner = self.window()
        self._popup = TagPickerDialog(
            owner,
            lang=self.lang,
            allow_create=self.tag_store is not None,
            allow_delete=self.tag_store is not None,
            allow_catalog_edit=self.tag_store is not None,
        )
        self._popup.tag_selected.connect(self._on_tag_selected)
        self._popup.tag_created.connect(self._create_and_add_tag)
        self._popup.tag_removed.connect(self._remove_tag)
        self._popup.tag_color_changed.connect(self._change_catalog_tag_color)
        self._popup.tag_edited.connect(self._update_catalog_tag)

    def _sync_popup_data(self) -> None:
        if self._popup is None:
            return
        self._popup.set_data(
            self._tags, self._tag_colors, self._catalog_tags, self._tag_counts
        )

    def _reload_catalog_snapshot(self) -> None:
        if self.tag_store is not None:
            self._catalog_tags = [dict(tag) for tag in self.tag_store.list_tags()]
            self._tag_counts = dict(self.tag_store.get_tag_counts())
        elif self.state is not None:
            self._catalog_tags = [dict(tag) for tag in self.state.tags]
            self._tag_counts = {}
        else:
            self._catalog_tags = []
            self._tag_counts = {}
        self._tag_colors = {
            item["tag"].casefold(): item.get("color", "#808080")
            for item in self._catalog_tags
        }

    def _refresh_counts(self) -> None:
        if self._suspend_catalog_refresh:
            return
        if self.tag_store is not None:
            try:
                self._tag_counts = dict(self.tag_store.get_tag_counts())
            except Exception as error:  # noqa: BLE001 - UI must survive DB failures
                self._report_operation_error(str(error))
                return
        self._count_refresh_timer.start(0)

    def _flush_count_refresh(self) -> None:
        if not self._suspend_catalog_refresh:
            self._render_presentations()

    def _refresh_cloud(self) -> None:
        self._refresh_counts()

    def _media_container(self) -> QWidget | None:
        current = self.parentWidget()
        while current is not None:
            if isinstance(current, QTabWidget):
                return current.currentWidget()
            current = current.parentWidget()
        window = self.window()
        if isinstance(window, QMainWindow):
            return window.centralWidget()
        return None

    def _render_assigned_tags(
        self,
        layout: QHBoxLayout | QVBoxLayout,
        parent: QWidget,
        *,
        vertical_rows: bool,
        removable: bool = False,
    ) -> None:
        tags = list(self._tags)
        counts = self._tag_counts
        if get_tag_cloud_sort_mode() == TagCloudWidget.SORT_QUANTITY:
            tags.sort(key=lambda tag: (-counts.get(tag.casefold(), 0), tag.casefold()))
        else:
            tags.sort(key=str.casefold)
        if not tags:
            layout.addWidget(QLabel("—", parent))
        for tag in tags:
            row_widget = QWidget(parent)
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            color = self._tag_colors.get(tag.casefold(), "#808080")
            label = TagButton(row_widget)
            label.setText(tag)
            label.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            label.setToolTip(tag)
            label.setCursor(Qt.CursorShape.PointingHandCursor)
            label.clicked.connect(lambda _, t=tag: self.tag_clicked.emit(t))
            label.setStyleSheet(APP_THEME.colored_button_qss(color, padding="2px 4px"))
            if vertical_rows:
                row.addStretch(1)
            row.addWidget(label)
            if not vertical_rows:
                row.addStretch(1)
            layout.addWidget(row_widget)
        if not vertical_rows:
            layout.addStretch(1)

    @staticmethod
    def _clear_layout(layout: QLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget() if item else None
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _remove_tag(self, tag: str) -> None:
        if tag.casefold() not in {current.casefold() for current in self._tags}:
            return
        self.tag_removed.emit(tag)
        if tag.casefold() in {current.casefold() for current in self._tags}:
            self._report_operation_error(
                self.lang.ui.tag_cloud.tag_assignment_save_error
            )
        elif self._popup is not None:
            self._popup.clear_operation_error()

    def _change_catalog_tag_color(self, tag: str, color: str) -> None:
        store = self.tag_store
        if store is None:
            self._report_operation_error(
                self.lang.ui.tag_cloud.tag_colors_database_required
            )
            return
        self._persist_catalog_change(lambda: store.set_tag_color(tag, color))

    def _update_catalog_tag(self, old_tag: str, new_tag: dict[str, Any]) -> None:
        store = self.tag_store
        if store is None:
            self._report_operation_error(
                self.lang.ui.tag_cloud.tags_database_required
            )
            return
        self._persist_catalog_change(
            lambda: store.update_catalog_tag(old_tag, new_tag["tag"], new_tag["color"]),
            on_success=lambda: setattr(
                self,
                "_tags",
                [
                    new_tag["tag"] if tag.casefold() == old_tag.casefold() else tag
                    for tag in self._tags
                ],
            ),
        )

    def _on_catalog_changed(self) -> None:
        if self._suspend_catalog_refresh:
            return
        try:
            self._reload_catalog_snapshot()
        except Exception as error:  # noqa: BLE001 - UI must survive DB failures
            self._report_operation_error(str(error))
            return
        self._render_presentations()

    def _on_media_sort_changed(self, index: int) -> None:
        set_tag_cloud_sort_mode(self.sort_combo.itemData(index))

    def _on_global_sort_mode_changed(self, mode: str) -> None:
        if self.sort_combo.currentData() != mode:
            self.sort_combo.blockSignals(True)
            self.sort_combo.setCurrentIndex(self.sort_combo.findData(mode))
            self.sort_combo.blockSignals(False)
        self._clear_layout(self.tags_layout)
        self._render_assigned_tags(
            self.tags_layout, self.tags_container, vertical_rows=True
        )

    def _on_tag_selected(self, tag: str) -> None:
        if tag.casefold() in {item.casefold() for item in self._tags}:
            return
        self.tag_added.emit(tag)
        if tag.casefold() in {item.casefold() for item in self._tags}:
            if self._popup is not None:
                self._popup.resolve_assignment(saved=True)
        elif self._popup is not None:
            self._popup.resolve_assignment(
                saved=False,
                error=self.lang.ui.tag_cloud.tag_assignment_save_error,
            )

    def _create_and_add_tag(self, tag: str) -> None:
        if not tag:
            return
        strings = self.lang.ui.tag_cloud
        is_valid, error_msg = validate_tag_name(
            tag,
            empty_error=strings.empty_tag_name_error,
            invalid_error=strings.invalid_tag_name_error,
        )
        if not is_valid:
            if self._popup is not None and self._popup.new_tag_edit is not None:
                self._popup.new_tag_edit.set_validation_error(error_msg)
            return
        existing_tag = next(
            (
                item["tag"]
                for item in self._catalog_tags
                if item["tag"].casefold() == tag.casefold()
            ),
            None,
        )
        if existing_tag is None:
            store = self.tag_store
            if store is None or not self._persist_catalog_change(
                lambda: store.add_catalog_tag(tag)
            ):
                return
        if self._popup is not None and self._popup.new_tag_edit is not None:
            self._popup.new_tag_edit.clear()
        self._assign_tag(existing_tag or tag)

    def _assign_tag(self, tag: str) -> None:
        if tag.casefold() in {item.casefold() for item in self._tags}:
            if self._popup is not None:
                self._popup.resolve_assignment(saved=True)
            return
        self.tag_added.emit(tag)
        if self._popup is None:
            return
        if tag.casefold() in {item.casefold() for item in self._tags}:
            self._popup.resolve_assignment(saved=True)
        else:
            self._popup.resolve_assignment(
                saved=False,
                error=self.lang.ui.tag_cloud.tag_assignment_save_error,
            )

    def _persist_catalog_change(
        self,
        operation: Callable[[], bool],
        *,
        on_success: Callable[[], None] | None = None,
    ) -> bool:
        self._suspend_catalog_refresh += 1
        try:
            saved = operation()
        except Exception as error:  # noqa: BLE001 - UI must survive persist failures
            self._report_operation_error(str(error))
            return False
        finally:
            self._suspend_catalog_refresh -= 1
        if not saved:
            self._report_operation_error(
                self.lang.ui.tag_cloud.tag_change_save_error
            )
            return False
        if on_success is not None:
            on_success()
        try:
            self._reload_catalog_snapshot()
        except Exception as error:  # noqa: BLE001 - UI must survive DB failures
            self._report_operation_error(str(error))
            return True
        self._render_presentations()
        if self._popup is not None:
            self._popup.clear_operation_error()
            self._popup.cloud.changed.emit()
        return True

    def _report_operation_error(self, message: str) -> None:
        if self._popup is not None:
            self._popup.report_operation_error(message)
