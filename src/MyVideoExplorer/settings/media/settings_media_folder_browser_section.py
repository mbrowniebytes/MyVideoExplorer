from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.db.db_scan_worker import ScanWorker
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.lang.lang_loader import LangLoader
from MyVideoExplorer.settings.media.settings_media_stats_worker import (
    SettingsMediaStatsWorker,
)
from MyVideoExplorer.settings.settings_media_db import rename_media_database_file
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    retain_background_worker,
)
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.buttons.delayed_delete_button import DelayedDeleteButton
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox
from MyVideoExplorer.widgets.labels.name_widget import NameWidget
from MyVideoExplorer.widgets.pickers.folder_picker_widget import FolderPickerWidget

logger = logging.getLogger(__name__)


class SettingsMediaFolderBrowserSection(QFrame, ThemableMixin):
    config_changed = Signal(dict, str, Any)
    remove_requested = Signal(dict)
    scan_started = Signal()
    scan_finished = Signal()
    scan_succeeded = Signal(dict)
    scan_stalled = Signal()
    SCAN_STALL_TIMEOUT_MS = 120_000

    def __init__(
        self,
        media_config: dict[str, Any],
        get_db_path_callback: Any,
        file_util: FileUtil,
        nfo_util: NfoParseUtil,
        parent: QWidget | None = None,
        scan_timeout_seconds: Callable[[], int] | None = None,
        validate_media_configs: Callable[[], list[str]] | None = None,
        scan_new_only: Callable[[], bool] | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.media_config = media_config
        self._ui_utils = UIUtils()
        self._required_field_validation_active = False
        self.get_db_path_callback = get_db_path_callback
        self.file_util = file_util
        self.nfo_util = nfo_util
        self.db_service = db_service
        self.scan_timeout_seconds = scan_timeout_seconds or (
            lambda: self.SCAN_STALL_TIMEOUT_MS // 1000
        )
        self.validate_media_configs = validate_media_configs
        self.scan_new_only = scan_new_only or (lambda: False)
        self.lang = LangLoader.get_lang("en")
        self.worker = None
        self._scan_allowed = True
        self._stats_worker: SettingsMediaStatsWorker | None = None
        self._stats_request_generation = 0
        self._scan_error = False
        self._scan_cancelled = False
        self._scan_stall_timer = QTimer(self)
        self._scan_stall_timer.setSingleShot(True)
        self._scan_stall_timer.setInterval(self.SCAN_STALL_TIMEOUT_MS)
        self._scan_stall_timer.timeout.connect(self._on_scan_stalled)

        self._build_ui()
        self.apply_theme()
        self._refresh_stats_labels(self.media_config)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Configuration UI (Label, Type, Icon, Path)
        row1_layout = QHBoxLayout()
        row1_layout.setContentsMargins(0, 0, 0, 0)

        self.label_edit = NameWidget(parent=self)
        self.label_edit.setText(self.media_config.get("label", ""))
        self.label_edit.setPlaceholderText("Media Name")
        self.label_edit.textChanged.connect(self._refresh_scan_button_state)
        self.label_edit.textChanged.connect(self._refresh_required_field_error_state)
        self.label_edit.editingFinished.connect(
            lambda: self.config_changed.emit(
                self.media_config, "label", self.label_edit.text()
            )
        )
        row1_layout.addWidget(self.label_edit)

        self.type_combo = SelectComboBox(self)
        self.type_combo.addItem("Movie", "movie")
        self.type_combo.addItem("Series", "series")
        current_type = self.media_config.get("media_type", "movie")
        index = self.type_combo.findData(current_type)
        if index >= 0:
            self.type_combo.setCurrentIndex(index)
        self.type_combo.currentTextChanged.connect(
            lambda text: self.config_changed.emit(
                self.media_config, "media_type", self.type_combo.currentData()
            )
        )
        row1_layout.addWidget(self.type_combo)

        # Delete button
        self.remove_btn = DelayedDeleteButton(parent=self)
        self.remove_btn.setFixedWidth(30)
        self.remove_btn.setToolTip(self.lang.ui.settings.folder_browser.remove_tooltip)
        self.remove_btn.clicked.connect(
            lambda: self.remove_requested.emit(self.media_config)
        )

        standard_icons = [
            "fa6s.folder",
            "fa6s.folder-open",
            "fa6s.folder-minus",
            "fa6s.folder-plus",
            "fa6s.video",
            "fa6s.film",
            "fa6s.tv",
            "fa6s.star",
            "fa6s.heart",
            "fa6s.user",
            "fa6s.users",
            "fa6s.home",
            "fa6s.search",
            "fa6s.cog",
            "fa6s.list",
            "fa6s.th",
            "fa6s.image",
            "fa6s.images",
            "fa6s.file",
            "fa6s.file-video",
            "fa6s.camera",
            "fa6s.camera-retro",
            "fa6s.compact-disc",
            "fa6s.database",
            "fa6s.download",
            "fa6s.external-link-alt",
            "fa6s.eye",
            "fa6s.eye-slash",
            "fa6s.fire",
            "fa6s.flag",
            "fa6s.globe",
            "fa6s.info-circle",
            "fa6s.music",
            "fa6s.play-circle",
            "fa6s.rss",
            "fa6s.tag",
            "fa6s.tags",
        ]
        self.icon_combo = SelectComboBox(self)
        for icon_name in standard_icons:
            self.icon_combo.addItem(APP_THEME.icon(icon_name), "", icon_name)

        current_icon = self.media_config.get("icon", "fa6s.folder")
        index = self.icon_combo.findData(current_icon)
        if index >= 0:
            self.icon_combo.setCurrentIndex(index)
        self.icon_combo.currentIndexChanged.connect(
            lambda index: self.config_changed.emit(
                self.media_config, "icon", self.icon_combo.itemData(index)
            )
        )
        row1_layout.addWidget(self.icon_combo)

        layout.addLayout(row1_layout)

        self.folder_picker = FolderPickerWidget(self, lang=self.lang)
        self.folder_picker.setVisible(False)
        self.folder_picker.selected_folder = self.media_config["path"]
        self.folder_picker.sig_selected_folder.connect(
            lambda payload: self._on_folder_selected(payload.data)
        )

        self.folder_edit = QLineEdit(self.media_config["path"], parent=self)
        self.folder_edit.setPlaceholderText("Media Path")
        self.folder_edit.textChanged.connect(self._refresh_scan_button_state)
        self.folder_edit.textChanged.connect(self._refresh_required_field_error_state)
        self.folder_edit.editingFinished.connect(
            lambda: self.config_changed.emit(
                self.media_config, "path", self.folder_edit.text()
            )
        )

        self.browse_btn = ActionButton(
            self,
            icon_name="fa6s.folder-open",
            tooltip=self.lang.ui.settings.folder_browser.browse_tooltip,
        )
        self.browse_btn.clicked.connect(self.folder_picker.pick_folder)

        row2_layout = QHBoxLayout()
        row2_layout.setContentsMargins(0, 0, 0, 0)
        row2_layout.addWidget(self.folder_edit)
        row2_layout.addWidget(self.browse_btn)
        row2_layout.addSpacing(10)
        row2_layout.addWidget(self.remove_btn)

        layout.addLayout(row2_layout)

        # Stats + Scan UI
        self.stats_layout = QHBoxLayout()
        self.stats_layout.setContentsMargins(0, 5, 0, 0)

        last_scanned_short, last_scanned_full = self._format_last_scanned(None)

        stats_icons = [
            "fa6s.folder",
            "fa6s.file",
            "fa6s.image",
            "fa6s.film",
            "fa6s.info-circle",
            "fa6s.file-alt",
            "fa6s.clock",
        ]
        icon_tooltips = {
            "fa6s.folder": "Subfolders",
            "fa6s.file": "Files",
            "fa6s.image": "Images",
            "fa6s.film": "Videos",
            "fa6s.info-circle": "NFO Files",
            "fa6s.file-alt": "Other Files",
            "fa6s.clock": f"Last Scanned: {last_scanned_full}",
        }

        stats_data = ["-", "-", "-", "-", "-", "-", last_scanned_short]

        for i, (icon_name, val) in enumerate(zip(stats_icons, stats_data)):
            pair_layout = QHBoxLayout()
            pair_layout.setContentsMargins(0, 0, 0, 0)
            pair_layout.setSpacing(1)
            pair_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            lbl = QLabel(val, parent=self)
            lbl.setObjectName(f"stats_val_{i}")
            lbl.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            # Keep counts compact while leaving room for longer timestamps.
            if icon_name == "fa6s.clock":
                lbl.setFixedWidth(110)
            elif icon_name == "fa6s.file":
                lbl.setFixedWidth(50)
            else:
                lbl.setFixedWidth(40)
            pair_layout.addWidget(lbl)

            icon_lbl = QLabel(parent=self)
            icon_lbl.setObjectName(f"stats_icon_{i}")
            icon_lbl.setPixmap(
                APP_THEME.icon(icon_name, color=APP_THEME.text_color).pixmap(16, 16)
            )
            icon_lbl.setToolTip(icon_tooltips.get(icon_name, ""))
            if icon_name == "fa6s.clock":
                lbl.setToolTip(icon_tooltips.get(icon_name, ""))
                icon_lbl.setToolTip(icon_tooltips.get(icon_name, ""))
            pair_layout.addWidget(icon_lbl)

            self.stats_layout.addLayout(pair_layout)

            if i < len(stats_icons) - 1:
                self.stats_layout.addSpacing(5)

        self.stats_layout.addStretch()

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setVisible(True)
        self.progress_bar.setFixedHeight(18)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_bar.setFormat("%p%")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet(APP_THEME.progress_bar_qss(active=False))

        self.scan_btn = ActionButton(
            self,
            icon_name="fa6s.rotate",
            tooltip=self.lang.ui.settings.folder_browser.scan_tooltip,
            text="Scan",
        )
        self.scan_btn.setFixedWidth(self.scan_btn.sizeHint().width() + 20)
        self.scan_btn.setEnabled(False)

        self.scan_btn.clicked.connect(
            lambda: self._start_scan(
                self.media_config, self.scan_btn, self.progress_bar
            )
        )
        self._refresh_scan_button_state()
        self.stats_layout.addWidget(self.scan_btn)

        layout.addLayout(self.stats_layout)
        layout.addWidget(self.progress_bar)

    def apply_theme(self) -> None:
        super().apply_theme()

        custom_qss = APP_THEME.settings_media_folder_browser_section_qss()
        if custom_qss not in self.styleSheet():
            self.setStyleSheet(self.styleSheet() + custom_qss)

    def set_configuration_enabled(self, enabled: bool) -> None:
        """Keep row data stable while its worker is scanning."""
        for widget in (
            self.label_edit,
            self.type_combo,
            self.icon_combo,
            self.folder_edit,
            self.browse_btn,
            self.remove_btn,
        ):
            widget.setEnabled(enabled)

    def set_scan_allowed(self, enabled: bool) -> None:
        """Update whether this folder can be scanned from the settings UI."""
        self._scan_allowed = enabled
        self._refresh_scan_button_state()

    def set_required_field_errors(self, enabled: bool) -> None:
        """Show validation borders for any missing required media fields."""
        self._required_field_validation_active = enabled
        if enabled:
            self._refresh_required_field_error_state()
            return
        self._ui_utils.set_error_border(self.label_edit, False)
        self._ui_utils.set_error_border(self.folder_edit, False)

    def _refresh_required_field_error_state(self, _text: str = "") -> None:
        if not self._required_field_validation_active:
            return
        self._ui_utils.set_error_border(
            self.label_edit, not bool(self.label_edit.text().strip())
        )
        self._ui_utils.set_error_border(
            self.folder_edit, not bool(self.folder_edit.text().strip())
        )

    def _rename_db_file_if_needed(self, media_config: dict[str, Any]) -> None:
        previous_label = str(media_config.get("_previous_label", "")).strip()
        current_label = str(media_config.get("label", "")).strip()
        if not previous_label or previous_label == current_label:
            media_config["_previous_label"] = current_label
            return

        previous_db = Path(self.get_db_path_callback(media_config, previous_label))
        current_db = Path(self.get_db_path_callback(media_config, current_label))
        rename_media_database_file(previous_db, current_db)
        media_config["_previous_label"] = current_label

    def _refresh_scan_button_state(self) -> None:
        if not hasattr(self, "scan_btn"):
            return

        label = self.label_edit.text().strip()
        path = self.folder_edit.text()
        worker = getattr(self, "worker", None)
        is_running = worker is not None and worker.isRunning()
        self.scan_btn.setEnabled(
            self._scan_allowed and bool(label) and bool(path) and not is_running
        )

    def apply_changes(self) -> None:
        previous_label = str(self.media_config.get("label", "")).strip()
        new_label = self.label_edit.text().strip()
        if new_label != previous_label:
            self.media_config["_previous_label"] = previous_label

        self.media_config["label"] = new_label
        self.media_config["media_type"] = self.type_combo.currentData()
        self.media_config["icon"] = self.icon_combo.currentData()
        self.media_config["path"] = self.folder_edit.text()
        self.config_changed.emit(self.media_config, "label", self.media_config["label"])
        self.config_changed.emit(
            self.media_config, "media_type", self.media_config["media_type"]
        )
        self.config_changed.emit(self.media_config, "icon", self.media_config["icon"])
        self.config_changed.emit(self.media_config, "path", self.media_config["path"])
        self._refresh_scan_button_state()

    @staticmethod
    def _format_scan_error(error: BaseException, media_config: dict[str, Any]) -> str:
        label = str(media_config.get("label", "")).strip()
        folder = str(media_config.get("path", ""))

        if not label:
            return "Please enter a media name before scanning."
        if not folder:
            return "Please choose a media folder before scanning."

        if (
            "media name is empty or contains no valid characters for database storage"
            in str(error).lower()
        ):
            return (
                f"The media name '{label}' is not valid for database storage. "
                "Use letters, numbers, spaces, dashes, or underscores and try again."
            )

        details = str(error).strip()
        if not details:
            details = "The database could not be written to disk."
        return (
            "The scan could not be saved to the database. "
            f"Please check the media name, folder path, and database permissions.\n\n{details}"
        )

    @staticmethod
    def _format_progress_error_text(message: str, max_len: int = 90) -> str:
        text = str(message).replace("\n", " ").strip()
        if len(text) > max_len:
            text = text[: max_len - 3].rstrip() + "..."
        return text

    def _show_scan_error(
        self,
        error: BaseException,
        media_config: dict[str, Any],
        progress_bar: QProgressBar | None = None,
    ) -> None:
        message = self._format_scan_error(error, media_config)
        if progress_bar is not None:
            self._scan_error = True
            progress_bar.setRange(0, 100)
            progress_bar.setValue(100)
            progress_bar.setTextVisible(True)
            progress_bar.setFormat(
                f"Error: {self._format_progress_error_text(message)}"
            )
            progress_bar.setStyleSheet(APP_THEME.error_progress_bar_qss())

    @staticmethod
    def _format_last_scanned(value: Any) -> tuple[str, str]:
        if not value:
            return "n/a", "n/a"
        try:
            return value.strftime("%m/%d %I%p").lower(), value.strftime(
                "%Y-%m-%d %I:%M%p"
            ).lower()
        except AttributeError:
            return "n/a", "n/a"

    def _refresh_stats_labels(self, media_config: dict[str, Any]) -> None:
        self._stats_request_generation += 1
        generation = self._stats_request_generation
        db_path = Path(str(self.get_db_path_callback(media_config)))
        if not db_path.is_file():
            self._apply_stats_values(None)
            return

        worker = SettingsMediaStatsWorker(
            str(db_path),
            str(media_config.get("path", "")),
            generation,
            db_service=self.db_service,
        )
        self._stats_worker = worker
        retain_background_worker(worker)
        worker.completed.connect(self._on_stats_completed)
        worker.failed.connect(self._on_stats_failed)
        worker.cancelled.connect(self._on_stats_cancelled)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _on_stats_completed(self, generation: int, stats: Any) -> None:
        if generation != self._stats_request_generation:
            return
        self._stats_worker = None
        self._apply_stats_values(stats)

    def _on_stats_failed(self, generation: int, error: str) -> None:
        if generation != self._stats_request_generation:
            return
        self._stats_worker = None
        logger.warning("Unable to refresh media-folder statistics: %s", error)
        self._apply_stats_values(None, error)

    def _on_stats_cancelled(self, generation: int) -> None:
        if generation == self._stats_request_generation:
            self._stats_worker = None

    def _apply_stats_values(self, stats: Any, error: str | None = None) -> None:
        last_scanned_short, last_scanned_full = self._format_last_scanned(
            stats.last_scanned if stats else None
        )
        stats_data = [
            str(stats.subfolders_count) if stats else "-",
            str(stats.files_count) if stats else "-",
            str(stats.images_count) if stats else "-",
            str(stats.videos_count) if stats else "-",
            str(stats.nfo_count) if stats else "-",
            str(stats.other_count) if stats else "-",
            last_scanned_short,
        ]

        for i, val in enumerate(stats_data):
            lbl = self.findChild(QLabel, f"stats_val_{i}")
            if lbl:
                lbl.setText(val)
                if i == 6:
                    tooltip = f"Last Scanned: {last_scanned_full}"
                    if error:
                        tooltip = f"{tooltip}\n{error}"
                    lbl.setToolTip(tooltip)

            icon_lbl = self.findChild(QLabel, f"stats_icon_{i}")
            if icon_lbl and i == 6:
                tooltip = f"Last Scanned: {last_scanned_full}"
                if error:
                    tooltip = f"{tooltip}\n{error}"
                icon_lbl.setToolTip(tooltip)

    def closeEvent(self, event) -> None:
        self._stats_request_generation += 1
        self._scan_cancelled = True
        for worker in (self.worker, self._stats_worker):
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
        super().closeEvent(event)

    def _reset_scan_stall_timeout(self, _progress: int | None = None) -> None:
        if self.worker is not None and self.worker.isRunning():
            self._scan_stall_timer.start()

    def _on_scan_stalled(self) -> None:
        worker = self.worker
        if worker is None or not worker.isRunning():
            return
        self._scan_error = True
        self._scan_cancelled = True
        self.scan_btn.setText("Stopping...")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.progress_bar.setTextVisible(True)
        timeout_seconds = self.SCAN_STALL_TIMEOUT_MS // 1000
        self.progress_bar.setFormat(
            f"Stalled for {timeout_seconds} seconds; stopping scan"
        )
        self.progress_bar.setStyleSheet(APP_THEME.error_progress_bar_qss())
        self.scan_stalled.emit()
        worker.requestInterruption()

    def _start_scan(
        self,
        media_config: dict[str, Any],
        scan_btn: ActionButton,
        progress_bar: QProgressBar,
    ) -> bool:
        self.apply_changes()
        label = str(media_config.get("label", "")).strip()
        folder = str(media_config.get("path", ""))
        if not label or not folder:
            QMessageBox.warning(
                self,
                "Scan required",
                "Please enter both a media name and a media folder before scanning.",
            )
            self._refresh_scan_button_state()
            return False

        validation_errors = (
            self.validate_media_configs()
            if self.validate_media_configs is not None
            else []
        )
        if validation_errors:
            QMessageBox.warning(
                self,
                self.lang.ui.settings.media.invalid_media_config_title,
                "\n".join(validation_errors),
            )
            return False

        try:
            self._rename_db_file_if_needed(media_config)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(
                self,
                "Invalid Media Name",
                str(exc),
            )
            return False

        self._scan_error = False
        self._scan_cancelled = False
        self._scan_active = False
        self._scan_stage = self.lang.scan_progress["scanning_media_subfolders"]
        self.scan_btn.setText("Scan")
        scan_btn.setEnabled(False)

        progress_bar.setRange(0, 100)
        progress_bar.setValue(0)
        progress_bar.setFormat(
            f"{self.lang.scan_progress['scanning_media_subfolders']} 0%"
        )
        progress_bar.setTextVisible(True)
        progress_bar.setStyleSheet(APP_THEME.progress_bar_qss(active=True))

        self.worker = ScanWorker(
            media_config,
            self.file_util,
            self.nfo_util,
            scan_new_only=self.scan_new_only(),
            db_service=self.db_service,
        )
        retain_background_worker(self.worker)
        self._scan_active = True
        self.worker.progress_init.connect(self._on_scan_progress_init)
        self.worker.progress_updated.connect(progress_bar.setValue)
        self.worker.progress_updated.connect(self._reset_scan_stall_timeout)
        self.worker.progress_stage.connect(self._on_scan_progress_stage)
        self.worker.progress_updated.connect(self._on_scan_progress_updated)
        self.worker.error.connect(self._on_scan_error)
        self.worker.cancelled.connect(self._on_scan_cancelled)
        self.worker.finished.connect(self._on_scan_finished)
        self.worker.start()
        self.scan_started.emit()
        timeout_seconds = self.scan_timeout_seconds()
        self._scan_stall_timer.setInterval(timeout_seconds * 1000)
        self._scan_stall_timer.start()
        return True

    def _on_scan_progress_init(self, _total: int) -> None:
        self.progress_bar.setRange(0, 100)

    def _on_scan_progress_stage(self, stage: str) -> None:
        self._scan_stage = stage

    def _on_scan_progress_updated(self, value: int) -> None:
        self.progress_bar.setFormat(f"{self._scan_stage} {value}%")

    def _on_scan_error(self, message: str) -> None:
        self._show_scan_error(
            RuntimeError(message), self.media_config, self.progress_bar
        )

    def _on_scan_cancelled(self) -> None:
        self._scan_cancelled = True

    def _on_scan_finished(self) -> None:
        scan_btn = self.scan_btn
        progress_bar = self.progress_bar
        media_config = self.media_config
        self._scan_stall_timer.stop()
        try:
            if self._scan_error or self._scan_cancelled:
                scan_btn.setText("Scan")
                self._refresh_scan_button_state()
                return

            progress_bar.setValue(100)
            progress_bar.setRange(0, 100)
            progress_bar.setFormat(f"{self.lang.scan_progress['done']} 100%")
            progress_bar.setTextVisible(False)
            progress_bar.setStyleSheet(APP_THEME.progress_bar_qss(active=False))
            scan_btn.setText("Scan")
            self._refresh_scan_button_state()

            self._refresh_stats_labels(media_config)
            self.scan_succeeded.emit(media_config)
        finally:
            self._scan_active = False
            worker = getattr(self, "worker", None)
            self.worker = None
            if worker is not None:
                worker.deleteLater()
            self.scan_finished.emit()

    def start_scan(self) -> bool:
        """Programmatically trigger a scan on this media folder section."""
        label = str(self.media_config.get("label", "")).strip()
        folder = str(self.media_config.get("path", ""))
        if not label or not folder:
            return False
        worker = getattr(self, "worker", None)
        if worker is not None and worker.isRunning():
            return False
        return self._start_scan(self.media_config, self.scan_btn, self.progress_bar)

    def _on_folder_selected(self, path: str) -> None:
        self.folder_edit.setText(path)
