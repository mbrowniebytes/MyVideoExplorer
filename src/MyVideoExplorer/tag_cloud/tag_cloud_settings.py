from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState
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
        try:
            source_tags = (
                self.tag_store.list_tags() if self.tag_store else self.state.tags
            )
            counts = self.tag_store.get_tag_counts() if self.tag_store else {}
        except Exception as error:  # noqa: BLE001 - UI must survive DB failures
            self.cloud.report_operation_error(str(error))
            return
        self._catalog_tags = [dict(tag) for tag in source_tags]
        self._tag_counts = dict(counts)
        self._render_cloud(preserve_editor=preserve_editor)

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
        try:
            self._tag_counts = self.tag_store.get_tag_counts() if self.tag_store else {}
        except Exception as error:  # noqa: BLE001 - UI must survive DB failures
            self.cloud.report_operation_error(str(error))
            return
        self._render_cloud(preserve_editor=True)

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
            self._persist_catalog_change(
                lambda: store.update_catalog_tag(
                    old_name, new_tag["tag"], new_tag["color"]
                )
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
            self._persist_catalog_change(
                lambda: store.add_catalog_tag(new_tag["tag"], new_tag["color"])
            )
            return
        self._persist_catalog_change(
            lambda: self.state.add_tag(new_tag["tag"], new_tag["color"])
        )

    def _on_tag_color_changed(self, tag_name: str, color: str) -> None:
        store = self.tag_store
        if store is not None:
            self._persist_catalog_change(lambda: store.set_tag_color(tag_name, color))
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
            self._persist_catalog_change(lambda: store.delete_catalog_tag(tag_name))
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
