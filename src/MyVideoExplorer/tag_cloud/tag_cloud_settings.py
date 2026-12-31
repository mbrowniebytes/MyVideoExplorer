from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.tag_cloud.tag_catalog_controller import TagCatalogController
from MyVideoExplorer.tag_cloud.tag_catalog_operation import TagCatalogOperation
from MyVideoExplorer.tag_cloud.tag_catalog_result import TagCatalogResult
from MyVideoExplorer.tag_cloud.tag_cloud_widget import TagCloudWidget


class TagCloudSettings(QWidget):
    tag_clicked = Signal(str)
    tag_search_requested = Signal(str)

    def __init__(
        self,
        state: SettingsState,
        tag_store: DbTags | None = None,
        parent: QWidget | None = None,
        *,
        lang: LangEn | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.tag_store = tag_store
        self.lang = lang or LangEn()
        self._catalog_tags: list[dict[str, str]] = []
        self._tag_counts: dict[str, int] = {}
        self._suspend_refresh = 0
        self._catalog_controller = (
            TagCatalogController(tag_store, self) if tag_store is not None else None
        )
        self._catalog_generation = 0
        self._catalog_busy = False
        if self._catalog_controller is not None:
            self._catalog_controller.result_ready.connect(self._on_catalog_result)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.cloud = TagCloudWidget(
            editable=True,
            deletable=True,
            show_search_button=True,
            show_add_button=True,
            confirm_delete_at_count=10,
            min_font_size=12,
            max_font_size=32,
            lang=self.lang,
            parent=self,
        )
        layout.addWidget(self.cloud)

        self.cloud.tag_added.connect(self._on_tag_added)
        self.cloud.tag_edited.connect(self._on_tag_edited)
        self.cloud.tag_color_changed.connect(self._on_tag_color_changed)
        self.cloud.tag_deleted.connect(self._on_tag_deleted)
        self.cloud.tag_selected.connect(self._on_tag_selected)
        self.cloud.tag_search_requested.connect(self.tag_search_requested)
        self.state.tags_changed.connect(self._on_tags_changed)
        self.state.tag_counts_changed.connect(self._on_tag_counts_changed)
        self.refresh()

    def refresh(self, *, preserve_editor: bool = True) -> None:
        if self._catalog_controller is not None:
            self._catalog_generation = self._catalog_controller.request_load(
                preserve_editor=preserve_editor
            )
            return
        try:
            source_tags = self.state.tags
        except Exception as error:  # noqa: BLE001 - UI must survive DB failures
            self.cloud.report_operation_error(str(error))
            return
        self._catalog_tags = [dict(tag) for tag in source_tags]
        self._tag_counts = {}
        self._render_cloud(preserve_editor=preserve_editor)

    def refresh_counts(self) -> None:
        if self._catalog_controller is not None:
            self._catalog_generation = self._catalog_controller.request_load(
                preserve_editor=True, refresh_catalog=False
            )
            return
        self._tag_counts = {}
        self._render_cloud(preserve_editor=True)

    def _on_catalog_result(self, result: TagCatalogResult) -> None:
        request = result.request
        if request.generation != self._catalog_generation:
            return
        if (
            request.operation is not TagCatalogOperation.LOAD
            and result.saved
            and result.tags is not None
        ):
            self._suspend_refresh += 1
            try:
                self.state.set_tags(
                    [{"tag": tag, "color": color} for tag, color in result.tags]
                )
                if request.operation is not TagCatalogOperation.SET_COLOR:
                    self.state.tag_counts_changed.emit()
            finally:
                self._suspend_refresh -= 1

        if result.tags is not None:
            self._catalog_tags = [
                {"tag": tag, "color": color} for tag, color in result.tags
            ]
        if result.counts is not None:
            self._tag_counts = dict(result.counts)
        if result.error:
            self.cloud.report_operation_error(result.error)
        elif request.operation is not TagCatalogOperation.LOAD and not result.saved:
            self.cloud.report_operation_error(
                self.lang.ui.tag_cloud.tag_change_save_error
            )
        else:
            self.cloud.clear_operation_error()
        if self._catalog_busy:
            self._catalog_busy = False
            self.cloud.setEnabled(True)
        if request.operation is TagCatalogOperation.ADD and not result.saved:
            return
        if result.tags is not None or result.counts is not None:
            self._render_cloud(preserve_editor=request.preserve_editor)

    def _render_cloud(self, *, preserve_editor: bool) -> None:
        self.cloud.set_tags(
            [
                {
                    **tag,
                    "qty": self._tag_counts.get(tag["tag"].casefold(), 0),
                }
                for tag in self._catalog_tags
            ],
            preserve_editor=preserve_editor,
        )

    def _on_tags_changed(self) -> None:
        if not self._suspend_refresh:
            self.refresh()

    def _on_tag_counts_changed(self) -> None:
        if self._suspend_refresh:
            return
        self.refresh_counts()

    def _persist_catalog_change(self, operation: Callable[[], Any]) -> bool:
        self._suspend_refresh += 1
        try:
            saved = operation()
        except Exception as error:  # noqa: BLE001 - UI must survive persist failures
            self.cloud.report_operation_error(str(error))
            return False
        finally:
            self._suspend_refresh -= 1
        if saved is False:
            self.cloud.report_operation_error(
                self.lang.ui.tag_cloud.tag_change_save_error
            )
            return False
        self.cloud.clear_operation_error()
        self.refresh(preserve_editor=False)
        self.cloud.changed.emit()
        return True

    def _on_tag_edited(self, old_name: str, new_tag: dict) -> None:
        store = self.tag_store
        if store is not None:
            if self._catalog_controller is None:
                return
            self._catalog_busy = True
            self.cloud.setEnabled(False)
            self.cloud.report_operation_error(
                self.lang.ui.tag_cloud.tag_catalog_updating
            )
            self._catalog_generation = self._catalog_controller.rename_tag(
                old_name, new_tag["tag"], new_tag["color"]
            )
            return
        self._persist_catalog_change(
            lambda: self.state.set_tags(
                [
                    new_tag if tag["tag"].casefold() == old_name.casefold() else tag
                    for tag in self.state.tags
                ]
            )
        )

    def _on_tag_added(self, new_tag: dict) -> None:
        store = self.tag_store
        if store is not None:
            if self._catalog_controller is None:
                return
            self._catalog_busy = True
            self.cloud.setEnabled(False)
            self.cloud.report_operation_error(
                self.lang.ui.tag_cloud.tag_catalog_updating
            )
            self._catalog_generation = self._catalog_controller.add_tag(
                new_tag["tag"], new_tag["color"]
            )
            return
        self._persist_catalog_change(
            lambda: self.state.add_tag(new_tag["tag"], new_tag["color"])
        )

    def _on_tag_color_changed(self, tag_name: str, color: str) -> None:
        store = self.tag_store
        if store is not None:
            if self._catalog_controller is None:
                return
            self._catalog_busy = True
            self.cloud.setEnabled(False)
            self.cloud.report_operation_error(
                self.lang.ui.tag_cloud.tag_catalog_updating
            )
            self._catalog_generation = self._catalog_controller.set_color(
                tag_name, color
            )
            return
        self._persist_catalog_change(
            lambda: self.state.set_tags(
                [
                    {**tag, "color": color}
                    if tag["tag"].casefold() == tag_name.casefold()
                    else tag
                    for tag in self.state.tags
                ]
            )
        )

    def _on_tag_selected(self, tag_name: str, checked: bool) -> None:
        if checked:
            self.tag_clicked.emit(tag_name)

    def _on_tag_deleted(self, tag_name: str) -> None:
        store = self.tag_store
        if store is not None:
            if self._catalog_controller is None:
                return
            self._catalog_busy = True
            self.cloud.setEnabled(False)
            self.cloud.report_operation_error(
                self.lang.ui.tag_cloud.tag_catalog_updating
            )
            self._catalog_generation = self._catalog_controller.delete_tag(tag_name)
            return
        self._persist_catalog_change(
            lambda: self.state.set_tags(
                [
                    tag
                    for tag in self.state.tags
                    if tag["tag"].casefold() != tag_name.casefold()
                ]
            )
        )
