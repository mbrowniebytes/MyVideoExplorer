from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.compare.compare_db_import_worker import CompareDbImportWorker
from MyVideoExplorer.compare.compare_model import COMPARE_COLUMNS, CompareTableModel
from MyVideoExplorer.compare.compare_worker import CompareWorker
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.reports.report_media_compare_worker import (
    MediaCompareReportWorker,
)
from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.settings.settings_state import (
    DEFAULT_COMPARE_WEIGHTS,
    SettingsState,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.combo_boxes.checkbox_combo_box import CheckboxComboBox
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox

if TYPE_CHECKING:
    from MyVideoExplorer.utils.filesystem.file_util import FileUtil


class CompareTab(SettingsBaseTab):
    """UI widget for the Compare sub-tab in Settings > Media."""

    quality_weights_changed = Signal(object)

    def __init__(
        self,
        state: SettingsState,
        log_util: LogUtil,
        file_util: FileUtil,
        lang: LangEn,
        parent: QWidget | None = None,
    ) -> None:
        """Initialize the compare tab.

        Args:
            state: Settings state (provides media configs).
            log_util: Logging utility.
            file_util: File utility.
            lang: Language strings.
            parent: Qt parent widget.
        """
        super().__init__(log_util, parent)
        self._state = state
        self._file_util = file_util
        self.lang = lang
        self._compare_dbs: dict[str, Path] = {}
        self._worker: CompareWorker | None = None
        self._import_worker: CompareDbImportWorker | None = None
        self._report_worker: MediaCompareReportWorker | None = None
        self._submitted_compare_db_path: Path | None = None
        self._results_db_path: Path | None = None
        self._model: CompareTableModel | None = None
        self._compare_weights = SettingsState._validated_compare_weights(
            getattr(state, "compare_weights", DEFAULT_COMPARE_WEIGHTS)
        )
        self._compare_weight_controls: dict[str, QSpinBox] = {}
        self._compare_weight_labels: dict[str, QLabel] = {}
        state_weights_changed = getattr(state, "compare_weights_changed", None)
        if state_weights_changed is not None:
            state_weights_changed.connect(self._on_state_compare_weights_changed)

        self._build_ui()
        self.apply_theme()

    def apply_theme(self) -> None:
        if not APP_THEME.is_refreshing:
            super().apply_theme()
            return

        compact_label_style = f"font-size: {max(1, APP_THEME.font_size - 1)}px;"
        self._compare_weights_title_label.setStyleSheet(
            APP_THEME.secondary_label_qss() + f"\nQLabel {{ {compact_label_style} }}"
        )
        self._compare_weights_help_icon.setStyleSheet(APP_THEME.help_icon_label_qss())
        for weight_label in self._compare_weight_labels.values():
            weight_label.setStyleSheet(compact_label_style)

        toggle_button = self._compare_weights_toggle_button
        toggle_button_style = APP_THEME.toggle_button_qss(toggle_button.objectName())
        toggle_button_style += """
            QToolButton#compare_weights_toggle:hover,
            QToolButton#compare_weights_toggle:checked:hover,
            QToolButton#compare_weights_toggle:pressed {
                background: transparent;
                border: none;
            }
        """
        toggle_button.setStyleSheet(toggle_button_style)

    def _build_ui(self) -> None:
        """Build the compare tab UI."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # First row: Compare media with Load DB button
        compare_row = QHBoxLayout()
        compare_row.setSpacing(10)
        compare_row.addStretch()

        self._compare_db_label = QLabel(self.lang.ui.compare.compare_media)
        self._compare_db_combo = SelectComboBox()
        self._compare_db_combo.setPlaceholderText(self.lang.ui.compare.load_db_first)
        self._compare_db_combo.setToolTip(self.lang.ui.compare.load_db_tooltip)
        self._compare_db_combo.setEnabled(False)

        self._import_btn = QPushButton(self.lang.ui.compare.load_db)
        self._import_btn.clicked.connect(self._on_import_db)

        compare_row.addWidget(self._compare_db_label)
        compare_row.addWidget(self._compare_db_combo, 1)
        compare_row.addWidget(self._import_btn)
        layout.addLayout(compare_row)

        # Second row: Local media with Compare button
        local_row = QHBoxLayout()
        local_row.setSpacing(10)
        local_row.addStretch()

        self._local_db_label = QLabel(self.lang.ui.compare.local_media)
        self._local_db_combo = SelectComboBox()
        self._local_db_combo.setPlaceholderText(self.lang.ui.compare.select_local)

        self._compare_btn = QPushButton(self.lang.ui.compare.compare)
        self._compare_btn.clicked.connect(self._on_compare)
        self._compare_btn.setEnabled(False)

        local_row.addWidget(self._local_db_label)
        local_row.addWidget(self._local_db_combo, 1)
        local_row.addWidget(self._compare_btn)
        layout.addLayout(local_row)

        self._local_db_combo.currentIndexChanged.connect(self._on_local_db_changed)
        self._compare_db_combo.currentIndexChanged.connect(self._on_compare_db_changed)

        # Populate database selectors
        self._populate_local_db_combo()
        self._populate_compare_db_combo()

        self._build_quality_weights_section(layout)

        # Progress bar
        self._progress_bar = QProgressBar()
        self._progress_bar.setVisible(False)
        layout.addWidget(self._progress_bar)

        self._query_error_label = QLabel()
        self._query_error_label.setWordWrap(True)
        self._query_error_label.setVisible(False)
        layout.addWidget(self._query_error_label)

        # Filter section
        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(10)

        self._status_label = QLabel(self.lang.ui.compare.status)
        self._status_checkbox = CheckboxComboBox(self, lang=self.lang)
        self._status_checkbox.set_items(["missing", "match", "similar"])
        self._status_checkbox.selection_changed.connect(self._on_status_changed)

        self._search_label = QLabel(self.lang.ui.compare.search)
        self._search_field = QLineEdit()
        self._search_field.setPlaceholderText(self.lang.ui.compare.search_placeholder)
        self._search_field.returnPressed.connect(self._on_search_changed)

        filter_layout.addWidget(self._status_label)
        filter_layout.addWidget(self._status_checkbox.widget)
        filter_layout.addStretch()
        filter_layout.addWidget(self._search_label)
        filter_layout.addWidget(self._search_field, 1)
        self._report_btn = QPushButton(self.lang.ui.compare.report)
        self._report_btn.clicked.connect(self._on_report_clicked)
        self._report_btn.setEnabled(False)
        filter_layout.addWidget(self._report_btn)
        layout.addLayout(filter_layout)

        # Table section
        self._table_view = QTableView()
        self._table_view.setAlternatingRowColors(True)
        self._table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self._table_view.setSortingEnabled(True)
        self._table_view.setStyleSheet(APP_THEME.table_qss())
        header = self._table_view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for i, col in enumerate(COMPARE_COLUMNS):
            width = int(col["width"])
            header.setDefaultSectionSize(width)
            if col["key"] == "row_number":
                header.setMinimumSectionSize(40)
            elif col["key"] == "match_score":
                header.setMinimumSectionSize(80)
        layout.addWidget(self._table_view, 1)

        # Pagination section
        page_layout = QHBoxLayout()
        page_layout.setSpacing(10)

        self._prev_btn = QPushButton(self.lang.ui.compare.previous)
        self._prev_btn.clicked.connect(self._on_prev_page)
        self._prev_btn.setEnabled(False)

        self._page_label = QLabel(self.lang.ui.compare.page.format(current=0, total=0))

        self._next_btn = QPushButton(self.lang.ui.compare.next)
        self._next_btn.clicked.connect(self._on_next_page)
        self._next_btn.setEnabled(False)

        page_layout.addWidget(self._prev_btn)
        page_layout.addWidget(self._page_label, 1)
        page_layout.addWidget(self._next_btn)
        layout.addLayout(page_layout)

    def _build_quality_weights_section(self, layout: QVBoxLayout) -> None:
        """Build editable quality weights in the settings-owned compare view."""
        media_strings = self.lang.ui.settings.media
        group = QGroupBox()
        section_layout = QVBoxLayout(group)
        section_layout.setContentsMargins(6, 4, 6, 4)
        section_layout.setSpacing(4)
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)
        self._compare_weights_title_label = QLabel(
            media_strings.compare_weights_group, group
        )
        compact_label_style = f"font-size: {max(1, APP_THEME.font_size - 1)}px;"
        header_layout.addWidget(self._compare_weights_title_label)
        header_layout.addStretch()

        self._compare_weights_help_icon = QLabel("?", group)
        self._compare_weights_help_icon.setStyleSheet(APP_THEME.help_icon_label_qss())
        self._compare_weights_help_icon.setFixedSize(16, 16)
        self._compare_weights_help_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._compare_weights_help_icon.setToolTip(media_strings.compare_weights_help)
        self._compare_weights_help_icon.setAccessibleName(
            media_strings.compare_weights_help_accessible_name
        )
        header_layout.addWidget(self._compare_weights_help_icon)

        self._compare_weights_toggle_button = QToolButton(group)
        self._compare_weights_toggle_button.setObjectName("compare_weights_toggle")
        self._compare_weights_toggle_button.setCheckable(True)
        self._compare_weights_toggle_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._compare_weights_toggle_button.setAutoRaise(True)
        self._compare_weights_toggle_button.setIconSize(QSize(16, 16))
        self._compare_weights_toggle_button.setFixedSize(28, 28)
        self._compare_weights_toggle_button.toggled.connect(
            self._on_compare_weights_toggled
        )
        header_layout.addWidget(self._compare_weights_toggle_button)
        section_layout.addLayout(header_layout)

        self._compare_weights_content = QWidget(group)
        controls_layout = QHBoxLayout(self._compare_weights_content)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(6)

        labels = {
            "bitrate": media_strings.compare_weight_bitrate,
            "audio_channels": media_strings.compare_weight_audio_channels,
            "resolution": media_strings.compare_weight_resolution,
            "codec": media_strings.compare_weight_codec,
            "file_size": media_strings.compare_weight_file_size,
            "subtitles": media_strings.compare_weight_subtitles,
        }
        for key, label in sorted(labels.items(), key=lambda item: item[1].casefold()):
            control_group = QWidget(self._compare_weights_content)
            control_layout = QVBoxLayout(control_group)
            control_layout.setContentsMargins(0, 0, 0, 0)
            control_layout.setSpacing(2)
            weight_label = QLabel(label, control_group)
            weight_label.setStyleSheet(compact_label_style)
            self._compare_weight_labels[key] = weight_label
            weight_spinbox = QSpinBox(control_group)
            weight_spinbox.setRange(0, 100)
            weight_spinbox.setMaximumWidth(90)
            weight_spinbox.setValue(self._compare_weights[key])
            weight_spinbox.valueChanged.connect(
                lambda value, weight_key=key: self._on_compare_weight_changed(
                    weight_key, value
                )
            )
            self._compare_weight_controls[key] = weight_spinbox
            control_layout.addWidget(weight_label)
            control_layout.addWidget(weight_spinbox)
            controls_layout.addWidget(control_group)

        section_layout.addWidget(self._compare_weights_content)
        self._set_compare_weights_expanded(False)
        layout.addWidget(group)

    def _on_compare_weights_toggled(self, collapsed: bool) -> None:
        """Update the controls visibility when the toggle button changes."""
        self._compare_weights_expanded = not collapsed
        self._compare_weights_content.setVisible(not collapsed)
        self._update_compare_weights_toggle(collapsed)

    def _set_compare_weights_expanded(self, expanded: bool) -> None:
        self._compare_weights_expanded = expanded
        self._compare_weights_content.setVisible(expanded)
        collapsed = not expanded
        self._compare_weights_toggle_button.blockSignals(True)
        self._compare_weights_toggle_button.setChecked(collapsed)
        self._compare_weights_toggle_button.blockSignals(False)

        self._update_compare_weights_toggle(collapsed)

    def _update_compare_weights_toggle(self, collapsed: bool) -> None:
        """Show the Nfo-style chevron and action for the current collapsed state."""
        icon = "fa6s.chevron-down" if collapsed else "fa6s.chevron-up"
        action = (
            self.lang.ui.settings.media.compare_weights_expand
            if collapsed
            else self.lang.ui.settings.media.compare_weights_collapse
        )
        self._compare_weights_toggle_button.setIcon(
            APP_THEME.icon(icon, color=APP_THEME.text_color)
        )
        self._compare_weights_toggle_button.setToolTip(action)
        self._compare_weights_toggle_button.setAccessibleName(action)
        self._compare_weights_toggle_button.setAccessibleName(action)

    def _on_compare_weight_changed(self, key: str, value: int) -> None:
        weights = dict(self._compare_weights)
        weights[key] = value
        set_weights = getattr(self._state, "set_compare_weights", None)
        if callable(set_weights):
            set_weights(weights)
        else:
            self._compare_weights = weights
            self._state.compare_weights = dict(weights)
            self.quality_weights_changed.emit(dict(weights))

    def _on_state_compare_weights_changed(self, weights: object) -> None:
        validated = SettingsState._validated_compare_weights(weights)
        if validated == self._compare_weights:
            return
        self._compare_weights = validated
        for key, spinbox in self._compare_weight_controls.items():
            spinbox.blockSignals(True)
            spinbox.setValue(validated[key])
            spinbox.blockSignals(False)
        self.quality_weights_changed.emit(dict(validated))

    def _get_selected_local_db_path(self) -> Path | None:
        """Get the DB path for the currently selected local media config.

        Returns:
            Path to the local database, or None if not selected.
        """
        data = self._local_db_combo.currentData()
        if data:
            return Path(data)
        return None

    def _get_selected_compare_db_path(self) -> Path | None:
        """Get the DB path for the currently selected compare database.

        Returns:
            Path to the compare database, or None if not selected.
        """
        data = self._compare_db_combo.currentData()
        if data:
            return Path(data)
        return None

    def _populate_local_db_combo(self) -> None:
        """Populate the local media combo box with all media configs."""
        current = self._local_db_combo.currentData()
        self._local_db_combo.clear()
        self._local_db_combo.addItem("", None)

        for config in self._state.media_configs:
            label = config.get("label", "")
            path = config.get("path", "")
            db_path = self._state.get_db_path(config)
            if label and path:
                display = f"{label}:{path}"
                self._local_db_combo.addItem(display, db_path)

        if current:
            idx = self._local_db_combo.findData(current)
            if idx >= 0:
                self._local_db_combo.setCurrentIndex(idx)

    def _populate_compare_db_combo(self) -> None:
        """Populate the compare media combo box with loaded compare databases."""
        current = self._compare_db_combo.currentData()
        self._compare_db_combo.clear()
        self._compare_db_combo.addItem("", None)

        # Scan for existing compare DBs in the tmp directory
        tmp_dir = Path("tmp")
        if tmp_dir.exists():
            for db_file in sorted(tmp_dir.glob("compare_*.db")):
                # Extract the media name from the filename
                media_name = db_file.stem.replace("compare_", "", 1)
                normalized_db_file = FileUtils.normalize_path(db_file)
                display = f"{media_name}:{normalized_db_file}"
                self._compare_db_combo.addItem(display, normalized_db_file)
                self._compare_dbs[media_name] = db_file

        if self._compare_dbs:
            self._compare_db_combo.setEnabled(True)

        if current:
            idx = self._compare_db_combo.findData(current)
            if idx >= 0:
                self._compare_db_combo.setCurrentIndex(idx)

    def _on_local_db_changed(self) -> None:
        """Handle local media database selection change."""
        self._update_compare_button_state()

    def _on_compare_db_changed(self) -> None:
        """Handle compare media database selection change."""
        self._update_compare_button_state()

    def _update_compare_button_state(self) -> None:
        """Enable/disable the compare button based on selections."""
        local_ok = self._get_selected_local_db_path() is not None
        compare_ok = self._get_selected_compare_db_path() is not None
        self._compare_btn.setEnabled(
            self._worker is None
            and self._import_worker is None
            and self._report_worker is None
            and local_ok
            and compare_ok
        )

    def _update_import_button_state(self) -> None:
        self._import_btn.setEnabled(
            self._worker is None
            and self._import_worker is None
            and self._report_worker is None
        )

    def _update_report_button_state(self) -> None:
        self._report_btn.setEnabled(
            self._results_db_path is not None
            and self._worker is None
            and self._import_worker is None
            and self._report_worker is None
        )

    def _set_worker_active(self, active: bool) -> None:
        """Keep selections stable while a comparison is running."""
        self._local_db_combo.setEnabled(not active)
        self._compare_db_combo.setEnabled(not active and bool(self._compare_dbs))
        self._update_import_button_state()
        if active:
            self._compare_btn.setEnabled(False)
        else:
            self._update_compare_button_state()
        self._update_report_button_state()

    def _on_import_db(self) -> None:
        """Handle import database button click."""
        if (
            self._worker is not None
            or self._import_worker is not None
            or self._report_worker is not None
        ):
            return

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            self.lang.ui.compare.import_title,
            "",
            "DuckDB Files (*.db);;All Files (*)",
        )
        if not file_path:
            return

        source_path = Path(FileUtils.normalize_path(file_path))
        media_name = source_path.stem
        worker = CompareDbImportWorker(source_path, media_name)
        self._import_worker = worker
        worker.finished.connect(self._on_import_worker_finished)
        worker.retain_until_finished()
        self._update_import_button_state()
        self._update_compare_button_state()
        self._update_report_button_state()
        try:
            worker.start()
        except RuntimeError as error:
            worker._release_after_finish()
            self._import_worker = None
            self._update_import_button_state()
            self._update_compare_button_state()
            self._update_report_button_state()
            self._show_import_failure(str(error))

    @Slot()
    def _on_import_worker_finished(self) -> None:
        """Register a successfully copied database or display the failure."""
        worker = self.sender()
        if (
            not isinstance(worker, CompareDbImportWorker)
            or worker is not self._import_worker
        ):
            return

        self._import_worker = None
        if worker.error is not None:
            self._show_import_failure(worker.error)
        elif worker.destination_path is not None:
            media_name = worker.media_name
            dest = worker.destination_path
            self._compare_dbs[media_name] = dest
            self._populate_compare_db_combo()
            idx = self._compare_db_combo.findData(FileUtils.normalize_path(dest))
            if idx >= 0:
                self._compare_db_combo.setCurrentIndex(idx)
            self._query_error_label.clear()
            self._query_error_label.setVisible(False)
            if self.log_util:
                self.log_util.info(f"Imported compare database: {dest}")

        self._update_import_button_state()
        self._update_compare_button_state()
        self._update_report_button_state()

    def _show_import_failure(self, error: str) -> None:
        if self.log_util:
            self.log_util.error(f"Failed to import database: {error}")
        self._query_error_label.setText(
            self.lang.ui.compare.import_error.format(error=error)
        )
        self._query_error_label.setVisible(True)

    def _on_compare(self) -> None:
        """Handle compare button click."""
        if self._worker is not None or self._report_worker is not None:
            return

        local_db = self._get_selected_local_db_path()
        compare_db = self._get_selected_compare_db_path()
        if local_db is None or compare_db is None:
            return

        self._submitted_compare_db_path = compare_db
        self._progress_bar.setVisible(True)
        self._progress_bar.setRange(0, 0)
        self._set_worker_active(True)

        worker = CompareWorker(
            local_db,
            compare_db,
        )
        self._worker = worker
        self._update_report_button_state()
        worker.progress.connect(self._on_progress)
        worker.finished.connect(self._on_worker_finished)
        worker.retain_until_finished()
        try:
            worker.start()
        except RuntimeError as error:
            worker._release_after_finish()
            self._worker = None
            self._submitted_compare_db_path = None
            self._progress_bar.setVisible(False)
            self._set_worker_active(False)
            if self.log_util:
                self.log_util.error(f"Failed to start comparison: {error}")

    def _on_progress(self, current: int, total: int, message: str) -> None:
        """Handle progress signal."""
        self._progress_bar.setFormat(message)

    @Slot()
    def _on_worker_finished(self) -> None:
        """Handle the completed thread and its submitted comparison result."""
        worker = self.sender()
        if not isinstance(worker, CompareWorker) or worker is not self._worker:
            return

        compare_db = self._submitted_compare_db_path
        result_count = worker.result_count
        error = worker.error
        self._worker = None
        self._submitted_compare_db_path = None
        self._results_db_path = compare_db
        self._progress_bar.setVisible(False)
        self._set_worker_active(False)

        if error is not None:
            if self.log_util:
                self.log_util.error(f"Comparison failed: {error}")
            return

        if compare_db is not None and result_count is not None:
            if self._model is not None:
                try:
                    self.quality_weights_changed.disconnect(
                        self._model.set_quality_weights
                    )
                except RuntimeError, TypeError:
                    pass
                shutdown = getattr(self._model, "shutdown", None)
                if callable(shutdown):
                    shutdown()
            self._model = CompareTableModel(
                compare_db, self, quality_weights=self._compare_weights
            )
            self.quality_weights_changed.connect(self._model.set_quality_weights)
            self._model.query_error_changed.connect(self._on_query_error_changed)
            self._model.page_loaded_changed.connect(self._update_pagination)
            self._on_query_error_changed(self._model.query_error)
            self._table_view.setModel(self._model)
            self._update_pagination()
            self._update_report_button_state()
            if self.log_util:
                self.log_util.info(f"Comparison complete: {result_count} results")

    def _on_report_clicked(self) -> None:
        """Prompt for a destination and start generating the comparison report."""
        compare_db_path = self._results_db_path
        if (
            compare_db_path is None
            or self._worker is not None
            or self._import_worker is not None
            or self._report_worker is not None
        ):
            return

        default_filename = f"mve_compare_{datetime.now():%Y%m%d%H%M}.csv"
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            self.lang.ui.compare.report_title,
            FileUtils.normalize_path(default_filename),
            "CSV Files (*.csv)",
        )
        if not file_path:
            return

        destination_path = Path(FileUtils.normalize_path(file_path))
        worker = MediaCompareReportWorker(compare_db_path, destination_path)
        self._report_worker = worker
        self._update_compare_button_state()
        self._update_report_button_state()
        worker.finished.connect(self._on_report_worker_finished)
        worker.retain_until_finished()
        try:
            worker.start()
        except RuntimeError as error:
            worker._release_after_finish()
            self._report_worker = None
            self._update_compare_button_state()
            self._update_report_button_state()
            self._show_report_failure(str(error))

    @Slot()
    def _on_report_worker_finished(self) -> None:
        """Restore controls and report whether the CSV was generated."""
        worker = self.sender()
        if (
            not isinstance(worker, MediaCompareReportWorker)
            or worker is not self._report_worker
        ):
            return

        error = worker.error
        self._report_worker = None
        self._update_compare_button_state()
        self._update_report_button_state()
        if worker.was_cancelled:
            return
        if error is not None:
            self._show_report_failure(error)
            return

        if self.log_util:
            self.log_util.info("Media comparison report created")
        QMessageBox.information(
            self,
            self.lang.ui.compare.report_complete_title,
            self.lang.ui.compare.report_complete_msg,
        )

    def _show_report_failure(self, error: str) -> None:
        if self.log_util:
            self.log_util.error(f"Media comparison report failed: {error}")
        QMessageBox.critical(
            self,
            self.lang.ui.compare.report_failed_title,
            self.lang.ui.compare.report_failed_msg.format(error=error),
        )

    @Slot(str)
    def _on_query_error_changed(self, error: str) -> None:
        """Show model query failures distinctly from successful empty results."""
        if error:
            self._query_error_label.setText(
                self.lang.ui.compare.query_error.format(error=error)
            )
            self._query_error_label.setVisible(True)
        else:
            self._query_error_label.clear()
            self._query_error_label.setVisible(False)

    def _on_status_changed(self, selected: list[str]) -> None:
        """Handle status filter change (multi-select)."""
        if self._model:
            self._model.set_status_filters(selected)
            self._update_pagination()

    def _on_search_changed(self) -> None:
        """Handle search field change."""
        if self._model:
            query = self._search_field.text().strip()
            self._model.set_search_query(query)
            self._update_pagination()

    def _on_prev_page(self) -> None:
        """Handle previous page button click."""
        if self._model and self._model.prev_page():
            self._update_pagination()

    def _on_next_page(self) -> None:
        """Handle next page button click."""
        if self._model and self._model.next_page():
            self._update_pagination()

    def _update_pagination(self) -> None:
        """Update pagination controls."""
        if self._model:
            current, total = self._model.page_info()
            self._page_label.setText(
                self.lang.ui.compare.page.format(current=current + 1, total=total)
            )
            self._prev_btn.setEnabled(current > 0)
            self._next_btn.setEnabled(current + 1 < total)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Cancel active comparison work and paged queries before the tab closes."""
        worker = getattr(self, "_worker", None)
        if worker is not None:
            worker.cancel()
            self._worker = None
            self._submitted_compare_db_path = None
        model = getattr(self, "_model", None)
        if model is not None:
            shutdown = getattr(model, "shutdown", None)
            if shutdown is not None:
                shutdown()
        super().closeEvent(event)
