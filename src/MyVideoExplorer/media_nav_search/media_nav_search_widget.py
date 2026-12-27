from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_nav_search.media_nav_search_chip_container import (
    MediaNavSearchChipContainer,
)
from MyVideoExplorer.media_nav_search.media_nav_search_chip_factory import (
    MediaNavSearchChipFactory,
)
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    MediaNavSearchCriteria,
    media_nav_search_criteria_as_filters,
)
from MyVideoExplorer.media_nav_search.media_nav_search_options_dialog import (
    MediaNavSearchOptionsDialog,
)
from MyVideoExplorer.tag_cloud.tag_picker_dialog import TagPickerDialog
from MyVideoExplorer.widgets.buttons.action_button import ActionButton


class _SearchSettingsData(Protocol):
    tags: list[dict[str, str]]


class _SearchTagStore(Protocol):
    def list_tags(self) -> list[dict[str, str]]: ...

    def get_tag_counts(self) -> dict[str, int]: ...


@dataclass(frozen=True)
class _TagCountsResult:
    generation: int
    counts: dict[str, int] | None = None
    error: str | None = None


class _TagCountsWorkerSignals(QObject):
    completed = Signal(object)


class _TagCountsWorker(QRunnable):
    def __init__(self, tag_store: _SearchTagStore, generation: int) -> None:
        super().__init__()
        self.tag_store = tag_store
        self.generation = generation
        self.signals = _TagCountsWorkerSignals()

    def run(self) -> None:
        try:
            result = _TagCountsResult(
                self.generation, counts=self.tag_store.get_tag_counts()
            )
        except Exception as error:  # noqa: BLE001 - counts have a UI fallback
            result = _TagCountsResult(self.generation, error=str(error))
        self.signals.completed.emit(result)


class _SearchSettings(Protocol):
    @property
    def settings_data_model(self) -> _SearchSettingsData: ...

    @property
    def tag_store(self) -> _SearchTagStore | None: ...


class MediaNavSearchWidget(QWidget):
    search_requested = Signal(object)
    clear_search_requested = Signal()
    create_filter_requested = Signal(list)  # list of filter dicts
    search_criteria_changed = Signal(bool)

    def __init__(
        self,
        settings: _SearchSettings,
        parent: QWidget | None = None,
        lang: LangEn | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.lang = lang or LangEn()
        self._selected_tags: list[str] = []
        self._tag_picker: TagPickerDialog | None = None
        self._options_dialog: MediaNavSearchOptionsDialog | None = None
        self._tag_counts_snapshot: dict[str, int] = {}
        self._tag_counts_loaded = False
        self._tag_count_generation = 0
        self._tag_count_worker_active = False
        self._tag_count_reload_pending = False
        self._tag_count_pool = QThreadPool(self)
        self._tag_count_pool.setMaxThreadCount(1)

        self.media_nav_search_box = QLineEdit(self)
        self.media_nav_search_box.setObjectName("media_nav_search_box")
        media_search_lang = self.lang.ui.media_nav_search
        self.media_nav_search_box.setPlaceholderText(
            media_search_lang.search_placeholder_dynamic.format(
                field=media_search_lang.search_field_labels["movie_name"].lower()
            )
        )
        self.media_nav_search_box.returnPressed.connect(self.submit_search)

        self.search_button = self._make_button(
            self.lang.ui.media_nav_search.search_button, "fa6s.magnifying-glass"
        )
        self.options_button = self._make_button(
            self.lang.ui.media_nav_search.search_options, "fa6s.sliders"
        )
        self.tag_button = self._make_button(
            self.lang.ui.media_nav_search.tags_button, "fa6s.tag"
        )
        self.clear_search_button = self._make_button(
            self.lang.ui.media_nav_search.clear_search, "fa6s.xmark"
        )
        self.search_button.setObjectName("media_nav_search_button")
        self.options_button.setObjectName("media_nav_search_options_button")
        self.clear_search_button.setObjectName("media_nav_clear_search_button")
        self.search_button.clicked.connect(self.submit_search)
        self.options_button.clicked.connect(self._show_options)
        self.tag_button.clicked.connect(self._show_tag_picker)
        self.clear_search_button.clicked.connect(self.clear_search)
        self.media_nav_search_box.textChanged.connect(self._on_criteria_changed)

        self.criteria_summary = MediaNavSearchChipContainer(self)
        self.selected_tags_container = self.criteria_summary
        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)

        # Create Filter button (hidden until criteria chips are shown)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.media_nav_search_box, 1)
        row.addWidget(self.search_button)
        row.addWidget(self.options_button)
        row.addWidget(self.tag_button)
        row.addWidget(self.clear_search_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(row)
        layout.addWidget(self.criteria_summary)
        layout.addWidget(self.status_label)

        self._build_options_dialog()
        tag_counts_changed = getattr(settings, "tag_counts_changed", None)
        if tag_counts_changed is not None:
            tag_counts_changed.connect(self._on_tag_counts_changed)
        self._request_tag_counts()

    @property
    def options_dialog(self) -> MediaNavSearchOptionsDialog:
        if self._options_dialog is None:
            raise RuntimeError("Media search options dialog is not initialized.")
        return self._options_dialog

    @staticmethod
    def _make_button(label: str, icon_name: str) -> ActionButton:
        button = ActionButton(icon_name=icon_name, tooltip=label)
        button.setFixedSize(36, 32)
        return button

    def _build_options_dialog(self) -> None:
        self._options_dialog = MediaNavSearchOptionsDialog(self.window(), self.lang)
        self._options_dialog.select_tags_button.clicked.connect(self._show_tag_picker)
        self._options_dialog.tag_remove_requested.connect(self.remove_selected_tag)
        self._options_dialog.criteria_changed.connect(self._on_criteria_changed)
        self._options_dialog.create_filter_requested.connect(
            self._create_filter_from_search_criteria
        )
        self._options_dialog.set_tag_colors(self._tag_colors())
        self._options_dialog.set_tag_counts(self._tag_counts())
        for radio in self.options_dialog.name_radios.values():
            radio.toggled.connect(self._update_search_placeholder)
        self._update_search_placeholder()

    def _tag_colors(self) -> dict[str, str]:
        catalog = self._tag_catalog()
        return {
            item["tag"].casefold(): item.get("color", "#808080")
            for item in catalog
            if isinstance(item, dict) and item.get("tag")
        }

    def _tag_catalog(self) -> list[dict[str, str]]:
        tag_store = getattr(self.settings, "tag_store", None)
        if tag_store is not None:
            return tag_store.list_tags()
        return self.settings.settings_data_model.tags

    def _tag_counts(self) -> dict[str, int]:
        return dict(self._tag_counts_snapshot)

    def _on_tag_counts_changed(self) -> None:
        self._request_tag_counts()

    def _request_tag_counts(self) -> None:
        if getattr(self.settings, "tag_store", None) is None:
            return
        self._tag_count_generation += 1
        if self._tag_count_worker_active:
            self._tag_count_reload_pending = True
            return
        self._start_tag_count_worker()

    def _start_tag_count_worker(self) -> None:
        tag_store = getattr(self.settings, "tag_store", None)
        if tag_store is None:
            return
        worker = _TagCountsWorker(tag_store, self._tag_count_generation)
        worker.signals.completed.connect(self._on_tag_counts_loaded)
        self._tag_count_worker_active = True
        self._tag_count_pool.start(worker)

    def _on_tag_counts_loaded(self, result: _TagCountsResult) -> None:
        self._tag_count_worker_active = False
        if result.generation == self._tag_count_generation:
            if result.counts is not None:
                self._tag_counts_snapshot = dict(result.counts)
                self._tag_counts_loaded = True
                self.options_dialog.set_tag_counts(self._tag_counts_snapshot)
                if self._tag_picker is not None:
                    catalog = self._tag_catalog()
                    self._tag_picker.set_data(
                        self._selected_tags,
                        self._tag_colors_for_catalog(catalog),
                        catalog,
                        self._tag_counts_snapshot,
                    )
        if self._tag_count_reload_pending:
            self._tag_count_reload_pending = False
            self._start_tag_count_worker()

    def _on_criteria_changed(self, *_args) -> None:
        self._refresh_criteria_summary()
        options = self.options_dialog
        person_field = options.selected_person_field()
        has_criteria = bool(
            self.media_nav_search_box.text().strip()
            or (person_field and options.person_inputs[person_field].text().strip())
            or options.selected_fields()
        )
        self.search_criteria_changed.emit(has_criteria)

    def _show_options(self) -> None:
        self._show_popup(self.options_dialog, self.options_button)

    def _show_tag_picker(self) -> None:
        if self._tag_picker is None:
            self._tag_picker = TagPickerDialog(
                self.window(), allow_create=False, allow_delete=False
            )
            self._tag_picker.tag_selected.connect(self.add_selected_tag)
        tag_store = getattr(self.settings, "tag_store", None)
        catalog = self._tag_catalog()
        colors = self._tag_colors_for_catalog(catalog)
        counts = self._tag_counts()
        self._tag_picker.set_data(self._selected_tags, colors, catalog, counts)
        self.options_dialog.set_tag_colors(colors)
        if (
            tag_store is not None
            and not self._tag_counts_loaded
            and not self._tag_count_worker_active
        ):
            self._request_tag_counts()
        self._show_popup(self._tag_picker, self.tag_button)

    @staticmethod
    def _tag_colors_for_catalog(
        catalog: list[dict[str, str]],
    ) -> dict[str, str]:
        return {
            item["tag"].casefold(): item.get("color", "#808080")
            for item in catalog
            if isinstance(item, dict) and item.get("tag")
        }

    @staticmethod
    def _show_popup(popup: QDialog, anchor: QWidget) -> None:
        pos = anchor.mapToGlobal(anchor.rect().bottomLeft())
        screen = anchor.screen()
        if screen is not None:
            available = screen.availableGeometry()
            popup_size = popup.sizeHint()
            width = min(popup_size.width(), available.width() - 20)
            height = min(popup_size.height(), available.height() - 20)
            popup.resize(width, height)
            x = min(pos.x(), available.right() - width - 10)
            y = min(pos.y(), available.bottom() - height - 10)
            popup.move(max(x, available.left()), max(y, available.top()))
        else:
            popup.move(pos)
        popup.show()
        popup.raise_()
        popup.activateWindow()

    def _update_search_placeholder(self, *_args) -> None:
        field = self.options_dialog.selected_name_field()
        media_search_lang = self.lang.ui.media_nav_search
        self.media_nav_search_box.setPlaceholderText(
            media_search_lang.search_placeholder_dynamic.format(
                field=media_search_lang.search_field_labels[field].lower()
            )
        )

    def add_selected_tag(self, tag: str) -> None:
        if tag and tag.casefold() not in {
            item.casefold() for item in self._selected_tags
        }:
            self._selected_tags.append(tag)
            self.options_dialog.tags_checkbox.setChecked(True)
            self.options_dialog.set_selected_tags(self._selected_tags)
            self._refresh_criteria_summary()

    def search_for_tag(
        self,
        tag: str,
        *,
        replace_selected_tags: bool = False,
        clear_query: bool = False,
    ) -> None:
        """Start a tag search with explicit additive or replacement semantics."""
        if clear_query:
            self.media_nav_search_box.clear()
        if replace_selected_tags:
            self._selected_tags.clear()
            self.options_dialog.set_selected_tags(self._selected_tags)
            self._refresh_criteria_summary()
        self.add_selected_tag(tag)
        self.submit_search()

    def remove_selected_tag(self, tag: str) -> None:
        self._selected_tags = [
            item for item in self._selected_tags if item.casefold() != tag.casefold()
        ]
        self.options_dialog.set_selected_tags(self._selected_tags)
        self._refresh_criteria_summary()

    def _refresh_criteria_summary(self, *_args) -> None:
        summary = self.criteria_summary
        summary.clear()
        options = self.options_dialog
        fields = options.selected_fields()
        criteria: list[tuple[str, str, Callable[[], None], int | None, bool]] = []
        tag_colors = self._tag_colors()
        criteria_colors: dict[str, str] = {}

        person_field = options.selected_person_field()
        if person_field:
            query = options.person_inputs[person_field].text().strip()
            if query:
                label = self.lang.ui.media_nav_search.search_field_labels[person_field]
                criteria.append(
                    (
                        f"{label}: {query}",
                        self.lang.ui.media_nav_search.clear_person_criterion.format(
                            label=label.lower()
                        ),
                        lambda selected=person_field: options.person_inputs[
                            selected
                        ].clear(),
                        None,
                        False,
                    )
                )
        if "year" in fields:
            year = options.year_combo.currentData()
            criteria.append(
                (
                    f"Year {options.year_operator.currentText()} {year}",
                    self.lang.ui.media_nav_search.clear_year_criterion,
                    lambda: options.year_combo.setCurrentIndex(0),
                    None,
                    False,
                )
            )
        if "tags" in fields:
            tag_counts = self._tag_counts()
            maximum_qty = max(tag_counts.values()) if tag_counts else 0
            for tag in options.selected_tags:
                qty = tag_counts.get(tag.casefold(), 0)
                font_size = MediaNavSearchChipFactory.compute_tag_font_size(
                    qty, maximum_qty
                )
                criteria.append(
                    (
                        tag,
                        self.lang.ui.media_nav_search.remove_tag.format(tag=tag),
                        lambda selected=tag: self.remove_selected_tag(selected),
                        font_size,
                        True,
                    )
                )
                color = tag_colors.get(tag.casefold())
                if color:
                    criteria_colors[tag] = color
        if "qty_played" in fields:
            operator, value = options.qty_criteria()
            criteria.append(
                (
                    f"Qty Played {operator} {value}",
                    self.lang.ui.media_nav_search.clear_qty_criterion,
                    lambda: options.qty_checkbox.setChecked(False),
                    None,
                    False,
                )
            )
        if "last_played" in fields:
            operator, start = options.date_criteria()
            label = f"Date Last Played {operator} {start}"
            criteria.append(
                (
                    label,
                    self.lang.ui.media_nav_search.clear_date_criterion,
                    lambda: options.date_checkbox.setChecked(False),
                    None,
                    False,
                )
            )

        for item in criteria:
            label = item[0]
            tooltip = item[1]
            callback = item[2]
            font_size = item[3]
            is_tag = item[4]
            if is_tag:
                chip = MediaNavSearchChipFactory.make_tag_chip(
                    label,
                    tooltip,
                    callback,
                    color=criteria_colors.get(label),
                    font_size=font_size,
                )
            else:
                chip = MediaNavSearchChipFactory.make_chip(
                    label,
                    tooltip,
                    callback,
                    color=criteria_colors.get(label),
                    font_size=font_size,
                )
            summary.flow_layout.addWidget(chip)
        has_criteria = bool(criteria)
        summary.setVisible(has_criteria)
        summary.refresh_height()

    def _collect_search_criteria(self) -> MediaNavSearchCriteria:
        options = self.options_dialog
        fields = options.selected_fields()
        qty_operator = qty_value = None
        date_operator = date_start = None
        if "qty_played" in fields:
            qty_operator, qty_value = options.qty_criteria()
        if "last_played" in fields:
            date_operator, date_start = options.date_criteria()

        selected_person_field = options.selected_person_field()
        return MediaNavSearchCriteria(
            query=self.media_nav_search_box.text(),
            fields=fields,
            tags=tuple(options.selected_tags) if "tags" in fields else (),
            name_field=options.selected_name_field(),
            secondary_field=selected_person_field,
            secondary_query=(
                options.person_inputs[selected_person_field].text()
                if selected_person_field is not None
                else ""
            ),
            year=options.year_combo.currentData() if "year" in fields else None,
            year_operator=options.year_operator.currentText(),
            qty_operator=qty_operator,
            qty_value=qty_value,
            date_operator=date_operator,
            date_start=date_start,
        )

    def _create_filter_from_search_criteria(self) -> None:
        try:
            criteria = self._collect_search_criteria()
        except ValueError as error:
            self.show_error(str(error))
            return
        if criteria.has_criteria:
            self.create_filter_requested.emit(
                media_nav_search_criteria_as_filters(criteria)
            )

    def submit_search(self) -> None:
        try:
            criteria = self._collect_search_criteria()
        except ValueError as error:
            self.show_error(str(error))
            return
        self.show_error("")
        if not criteria.has_criteria:
            self.clear_search_requested.emit()
            return
        self.search_requested.emit(criteria)

    def clear_search(self) -> None:
        self.media_nav_search_box.clear()
        self._selected_tags.clear()
        self.options_dialog.clear_values()
        self._refresh_criteria_summary()
        self.show_error("")
        self.clear_search_requested.emit()

    def show_error(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setVisible(bool(message))

    def show_searching(self) -> None:
        self.status_label.setText(self.lang.ui.media_nav_search.searching)
        self.status_label.setVisible(True)
