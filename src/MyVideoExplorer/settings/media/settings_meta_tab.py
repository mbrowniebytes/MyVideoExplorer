from __future__ import annotations

import logging
import os
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.db.models.ffprobe_stats import FfprobeStats
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.media.settings_meta_stats_worker import (
    SettingsMetaStatsWorker,
)
from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.settings.settings_state import (
    DEFAULT_SCAN_MEDIA_OPTION,
    SCAN_MEDIA_OPTION_NEW_ONLY,
    SCAN_MEDIA_OPTION_RESCAN_ALL,
    SettingsState,
)
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    retain_background_worker,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.media.ffprobe_worker import FfprobeWorker
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox

logger = logging.getLogger(__name__)


class SettingsMetaTab(SettingsBaseTab):
    """Settings sub-tab for ffmpeg-based media metadata scanning configuration."""

    scan_activity_changed = Signal(bool)
    scan_requested = Signal(object)

    def __init__(
        self,
        state: SettingsState,
        log_util: LogUtil,
        file_util: FileUtil,
        lang: LangEn,
        parent: QWidget | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        super().__init__(log_util, parent)
        self.state = state
        self.file_util = file_util
        self.lang = lang
        self.db_service = db_service
        self._current_worker: FfprobeWorker | None = None
        self._scan_index = 0
        self._scan_configs: list[dict[str, str]] = []
        self._scan_new_only = False
        self._ffmpeg_folder = ""
        self._scan_errors: list[str] = []
        self._meta_stats_by_label: dict[str, FfprobeStats | None] = {}
        self._meta_stats_errors: dict[str, str] = {}
        self._meta_stats_workers: set[SettingsMetaStatsWorker] = set()
        self._stats_request_generation = 0
        self._closing = False
        self._scan_active = False
        self._stop_requested = False

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        self.main_widget = QWidget(self)
        self.content_layout = QVBoxLayout(self.main_widget)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(15)

        self._build_ui()

        scroll.setWidget(self.main_widget)
        self._layout.addWidget(scroll)

    # ---- UI Construction ----

    def _build_ui(self) -> None:
        # ffmpeg label
        ffmpeg_label = QLabel(self.lang.ui.settings.meta.ffmpeg_label, parent=self)
        ffmpeg_label.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 1))
        ffmpeg_label.setStyleSheet(APP_THEME.label_qss("secondary"))
        self.content_layout.addWidget(ffmpeg_label)

        # Download link
        self.ffmpeg_download_link = QLabel(
            f'<a href="https://ffmpeg.org/download.html">{self.lang.ui.settings.meta.download_link}</a>',
            parent=self,
        )
        self.ffmpeg_download_link.setTextFormat(Qt.TextFormat.RichText)
        self.ffmpeg_download_link.setOpenExternalLinks(True)
        self.ffmpeg_download_link.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextBrowserInteraction
        )
        self.ffmpeg_download_link.setStyleSheet(
            APP_THEME.link_label_qss(APP_THEME.config.color_status_link)
        )
        self.ffmpeg_download_link.linkActivated.connect(self._on_download_link_clicked)

        # ffmpeg path picker
        path_layout = QHBoxLayout()
        path_layout.setSpacing(5)

        self.ffmpeg_path_edit = QLineEdit(parent=self)
        self.ffmpeg_path_edit.setPlaceholderText(self.lang.ui.settings.meta.placeholder)
        self.ffmpeg_path_edit.textChanged.connect(self._on_ffmpeg_path_changed)
        path_layout.addWidget(self.ffmpeg_path_edit)

        browse_btn = QPushButton(self.lang.ui.settings.meta.browse, parent=self)
        browse_btn.clicked.connect(self._on_browse_ffmpeg)
        path_layout.addWidget(browse_btn)

        self.content_layout.addLayout(path_layout)

        # ffmpeg download link and status
        ffmpeg_info_layout = QHBoxLayout()
        ffmpeg_info_layout.setSpacing(5)
        ffmpeg_info_layout.addWidget(self.ffmpeg_download_link)

        self.ffmpeg_status_label = QLabel(parent=self)
        self.ffmpeg_status_label.hide()
        ffmpeg_info_layout.addWidget(self.ffmpeg_status_label)
        self.content_layout.addLayout(ffmpeg_info_layout)

        # Scan target and mode dropdowns
        target_layout = QHBoxLayout()
        target_layout.setSpacing(5)
        target_label = QLabel(self.lang.ui.settings.meta.scan_media, parent=self)
        target_layout.addWidget(target_label)

        self.scan_target_combo = SelectComboBox(self)
        self._populate_scan_targets()
        target_layout.addWidget(self.scan_target_combo, 1)

        self.scan_meta_option = SelectComboBox(self)
        self.scan_meta_option.addItem(
            self.lang.ui.settings.meta.scan_new_only,
            SCAN_MEDIA_OPTION_NEW_ONLY,
        )
        self.scan_meta_option.addItem(
            self.lang.ui.settings.meta.rescan_all,
            SCAN_MEDIA_OPTION_RESCAN_ALL,
        )
        self.scan_meta_option.setCurrentIndex(
            self.scan_meta_option.findData(DEFAULT_SCAN_MEDIA_OPTION)
        )
        target_layout.addWidget(self.scan_meta_option)

        self.content_layout.addLayout(target_layout)

        # Scan button + Stop button
        scan_btn_layout = QHBoxLayout()
        self.scan_button = ActionButton(
            self,
            icon_name="fa6s.magnifying-glass",
            tooltip=self.lang.ui.settings.meta.scan_tooltip,
            text=self.lang.ui.settings.meta.scan,
        )
        self.scan_button.clicked.connect(self._on_scan_clicked)
        self.scan_button.setEnabled(False)
        scan_btn_layout.addWidget(self.scan_button)

        self.stop_button = ActionButton(
            self,
            icon_name="fa6s.stop",
            tooltip=self.lang.ui.settings.meta.stop_tooltip,
            text=self.lang.ui.settings.meta.stop,
        )
        self.stop_button.clicked.connect(self._on_stop_clicked)
        self.stop_button.hide()
        scan_btn_layout.addWidget(self.stop_button)

        self.scan_stats_layout = QHBoxLayout()
        self.scan_stats_layout.setContentsMargins(0, 0, 0, 0)
        scan_btn_layout.addLayout(self.scan_stats_layout, 1)
        self.content_layout.addLayout(scan_btn_layout)
        self.scan_target_combo.currentTextChanged.connect(self._refresh_scan_stats)

        # Folder progress label (e.g., "Scanning M1a (1 of 4)")
        self.folder_progress_label = QLabel(parent=self)
        self.folder_progress_label.hide()
        self.folder_progress_label.setStyleSheet(APP_THEME.label_qss("secondary"))
        self.content_layout.addWidget(self.folder_progress_label)

        # Progress bar
        self.progress_bar = QProgressBar(self)
        self.progress_bar.hide()
        self.progress_bar.setRange(0, 0)
        self.content_layout.addWidget(self.progress_bar)

        # Stage label (shows current file / status)
        self.stage_label = QLabel(parent=self)
        self.stage_label.hide()
        self.stage_label.setStyleSheet(APP_THEME.label_qss("secondary"))
        self.content_layout.addWidget(self.stage_label)

        self.content_layout.addStretch()

        # Save/Reset buttons
        save_btn_container = QWidget(self)
        save_btn_container.setObjectName("meta_settings_footer")
        save_btn_layout = QHBoxLayout(save_btn_container)
        save_btn_layout.setContentsMargins(20, 15, 20, 15)

        self.reset_btn = self._build_reset_button(
            self.lang.ui.settings.meta.reset_btn, self.reset_settings
        )

        self.save_btn = QPushButton(self.lang.ui.settings.meta.save_btn, parent=self)
        self.save_btn.clicked.connect(self._save_meta_settings)

        save_btn_layout.addWidget(self.reset_btn)
        save_btn_layout.addStretch()
        save_btn_layout.addWidget(self.save_btn)

        self.content_layout.addWidget(
            save_btn_container,
            alignment=Qt.AlignmentFlag.AlignBottom,
        )

        # Initialize from state
        self._load_from_state()

    # ---- Actions ----

    def _on_download_link_clicked(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    def _on_browse_ffmpeg(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, self.lang.ui.settings.meta.browse_title
        )
        if folder:
            normalized = self.file_util.normalize_path(folder)
            self.ffmpeg_path_edit.setText(normalized)

    def _on_ffmpeg_path_changed(self, text: str) -> None:
        self._validate_ffmpeg_path()
        self._on_setting_changed()

    def _selected_scan_configs(self, *, deep_copy: bool) -> list[dict[str, Any]]:
        """Media configs matching the scan-target combo ('All' or one label)."""
        target = self.scan_target_combo.currentText()
        if target == self.lang.ui.settings.meta.scan_all:
            configs = self.state.media_configs
        else:
            configs = [
                config
                for config in self.state.media_configs
                if config.get("label") == target
            ]
        return deepcopy(configs) if deep_copy else list(configs)

    def _on_scan_clicked(self) -> None:
        if self._closing or self._scan_active:
            return
        target = self.scan_target_combo.currentText()
        scan_new_only = (
            self.scan_meta_option.currentData() == SCAN_MEDIA_OPTION_NEW_ONLY
        )
        ffmpeg_folder = self.ffmpeg_path_edit.text().strip()

        if not ffmpeg_folder or not self._is_ffmpeg_valid():
            return

        # Determine which media configs to scan
        configs = self._selected_scan_configs(deep_copy=False)

        if not configs:
            return

        self._stats_request_generation += 1
        for stats_worker in self._meta_stats_workers:
            if stats_worker.isRunning():
                stats_worker.requestInterruption()
        for config in configs:
            label = str(config.get("label", ""))
            self._meta_stats_by_label[label] = FfprobeStats(0, 0, 0, 0, None)
            self._meta_stats_errors.pop(label, None)
        self._display_scan_stats(self._get_display_configs())

        # UI: show progress, hide scan, show stop
        self.scan_button.setEnabled(False)
        self.scan_button.hide()
        self.stop_button.show()
        self.progress_bar.show()
        self.progress_bar.setRange(0, 0)
        self.folder_progress_label.show()
        self.stage_label.show()
        self.stage_label.setText(self.lang.ui.settings.meta.starting_scan)

        # Emit signal for external listeners
        payload = SignalPayload(
            data={
                "ffmpeg_path": ffmpeg_folder,
                "target": "all"
                if target == self.lang.ui.settings.meta.scan_all
                else target,
                "scan_new_only": scan_new_only,
            },
            sender=self.__class__.__name__,
            name="Scan Requested",
            description="User requested an ffmpeg-based media scan.",
            flow=SignalFlow.USER_INPUT,
        )
        self.scan_requested.emit(payload)

        # Start scanning sequentially
        self._scan_index = 0
        self._scan_configs = deepcopy(configs)
        self._scan_new_only = scan_new_only
        self._ffmpeg_folder = ffmpeg_folder
        self._scan_errors = []
        self._scan_active = True
        self._stop_requested = False
        self.scan_activity_changed.emit(True)
        self._start_next_scan()

    def _start_next_scan(self) -> None:
        try:
            if self._scan_index >= len(self._scan_configs):
                self._on_all_scans_finished()
                return

            config = self._scan_configs[self._scan_index]
            config_label = str(config.get("label", "Unnamed"))
            total_configs = len(self._scan_configs)
            current_index = self._scan_index + 1

            self.folder_progress_label.setText(
                self.lang.ui.settings.meta.scanning.format(
                    label=config_label, current=current_index, total=total_configs
                )
            )

            worker = FfprobeWorker(
                ffmpeg_folder=self._ffmpeg_folder,
                media_config=config,
                scan_new_only=self._scan_new_only,
                file_util=self.file_util,
                parent=None,
                db_service=self.db_service,
            )
            self._current_worker = worker
            retain_background_worker(worker)

            worker.progress_init.connect(self._on_worker_progress_init)
            worker.progress_updated.connect(self._on_worker_progress_updated)
            worker.progress_stage.connect(self._on_worker_stage)
            worker.stats_updated.connect(self._on_worker_stats_updated)
            worker.scan_summary.connect(self._on_worker_scan_summary)
            worker.error.connect(self._on_worker_error)
            worker.finished.connect(self._on_worker_finished)

            worker.start()
        except Exception:
            logger.exception("Error starting ffprobe worker")
            self._on_scan_finished()

    def _safe_slot(self, action, log_context: str) -> None:
        """Run a worker-signal slot body; UI/worker failures must not propagate."""
        try:
            action()
        except Exception as exc:  # noqa: BLE001 - slot must not break worker flow
            logger.error("Error in %s handler: %s", log_context, exc)

    def _on_worker_progress_init(self, total: int) -> None:
        def apply() -> None:
            self.progress_bar.setMaximum(total)
            self.progress_bar.setValue(0)

        self._safe_slot(apply, "progress_init")

    def _on_worker_progress_updated(self, current: int, file_name: str) -> None:
        def apply() -> None:
            self.progress_bar.setValue(current)
            self.stage_label.setText(
                self.lang.ui.settings.meta.progress.format(
                    current=current, total=self.progress_bar.maximum(), file=file_name
                )
            )

        self._safe_slot(apply, "progress_updated")

    def _on_worker_stage(self, stage: str) -> None:
        def apply() -> None:
            self.stage_label.setText(stage)

        self._safe_slot(apply, "stage")

    def _on_worker_scan_summary(
        self, successful: int, skipped: int, failed: int
    ) -> None:
        def apply() -> None:
            self.stage_label.setText(
                self.lang.ui.settings.meta.scan_summary.format(
                    successful=successful, skipped=skipped, failed=failed
                )
            )

        self._safe_slot(apply, "scan summary")

    def _on_worker_error(self, message: str) -> None:
        def apply() -> None:
            error = self.lang.ui.settings.meta.error.format(message=message)
            self._scan_errors.append(error)
            self.stage_label.setText(error)
            self.stage_label.show()

        self._safe_slot(apply, "error")

    def _on_worker_finished(self) -> None:
        try:
            # Clean up the finished worker
            if self._current_worker is not None:
                self._current_worker.deleteLater()
                self._current_worker = None

            if self._closing:
                return
            if self._stop_requested:
                self._stop_requested = False
                self._on_scan_finished()
                return

            self._scan_index += 1
            if self._scan_index >= len(self._scan_configs):
                self._on_scan_finished()
            else:
                self._start_next_scan()
        except Exception:
            logger.exception("Error in worker finished handler")
            self._on_scan_finished()

    def _on_all_scans_finished(self) -> None:
        self._on_scan_finished()

    def _on_scan_finished(self) -> None:
        self._scan_active = False
        self.scan_activity_changed.emit(False)
        self.progress_bar.hide()
        self.folder_progress_label.hide()
        self.stop_button.hide()
        self.scan_button.show()
        self.scan_button.setEnabled(self._is_ffmpeg_valid())
        if self._scan_errors:
            self.stage_label.setText("\n".join(self._scan_errors))
            self.stage_label.show()

    def _on_stop_clicked(self) -> None:
        if hasattr(self, "_current_worker") and self._current_worker is not None:
            logger.info("Stop button clicked — requesting interruption")
            self._stop_requested = True
            self._current_worker.requestInterruption()
            self.stage_label.setText(self.lang.ui.settings.meta.cancelling)

    def closeEvent(self, event) -> None:
        self._closing = True
        if self._current_worker is not None and self._current_worker.isRunning():
            self._current_worker.requestInterruption()
        super().closeEvent(event)

    # ---- Validation ----

    def _find_ffprobe_binary(self, folder_path: str) -> Path | None:
        """Check for the ffprobe binary used by the metadata worker.

        On Windows, looks for `ffprobe.exe`; otherwise, looks for `ffprobe`.
        """
        folder = Path(folder_path)
        if not folder.is_dir():
            return None

        binary_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        binary_path = folder / binary_name
        return binary_path if binary_path.is_file() else None

    def _validate_ffmpeg_path(self) -> bool:
        """Validate the current ffmpeg path and update UI accordingly."""
        path_text = self.ffmpeg_path_edit.text().strip()

        if not path_text:
            self.ffmpeg_status_label.hide()
            self.scan_button.setEnabled(False)
            return False

        binary = self._find_ffprobe_binary(path_text)
        if binary is not None:
            self.ffmpeg_status_label.setText(self.lang.ui.settings.meta.ffprobe_found)
            self.ffmpeg_status_label.setStyleSheet(
                APP_THEME.status_label_qss(APP_THEME.config.color_status_success)
            )
            self.ffmpeg_status_label.show()
            self.scan_button.setEnabled(True)
            return True
        self.ffmpeg_status_label.setText(self.lang.ui.settings.meta.ffprobe_not_found)
        self.ffmpeg_status_label.setStyleSheet(
            APP_THEME.status_label_qss(APP_THEME.config.color_status_error)
        )
        self.ffmpeg_status_label.show()
        self.scan_button.setEnabled(False)
        return False

    def _is_ffmpeg_valid(self) -> bool:
        path_text = self.ffmpeg_path_edit.text().strip()
        if not path_text:
            return False
        return self._find_ffprobe_binary(path_text) is not None

    # ---- Data binding ----

    def _populate_scan_targets(self) -> None:
        self.scan_target_combo.clear()
        self.scan_target_combo.addItem(self.lang.ui.settings.meta.scan_all)
        for config in self.state.media_configs:
            label = config.get("label", "Unnamed")
            if label:
                self.scan_target_combo.addItem(label)

    def _format_last_probed(self, value: datetime | None) -> str:
        if not value:
            return self.lang.ui.settings.meta.na
        try:
            return value.strftime("%m/%d %I%p").lower()
        except AttributeError:
            return self.lang.ui.settings.meta.na

    def _format_last_probed_tooltip(self, value: datetime | None) -> str:
        if not value:
            return self.lang.ui.settings.meta.na
        try:
            return value.strftime("%Y-%m-%d %I:%M%p").lower()
        except AttributeError:
            return self.lang.ui.settings.meta.na

    def _clear_stats_layout(self) -> None:
        """Remove all widgets from the stats layout."""
        while self.scan_stats_layout.count():
            item = self.scan_stats_layout.takeAt(0)
            if item is None:
                continue
            w = item.widget()
            if w is not None:
                w.deleteLater()
            else:
                nested = item.layout()
                if nested is not None:
                    # Recursively clear nested layout items
                    while nested.count():
                        nested_item = nested.takeAt(0)
                        if nested_item is None:
                            continue
                        nw = nested_item.widget()
                        if nw is not None:
                            nw.deleteLater()
                        else:
                            nlayout = nested_item.layout()
                            if nlayout is not None:
                                nlayout.deleteLater()
                    nested.deleteLater()

    def _refresh_scan_stats(self, _target: str | None = None) -> None:
        self._stats_request_generation += 1
        generation = self._stats_request_generation
        for worker in self._meta_stats_workers:
            if worker.isRunning():
                worker.requestInterruption()

        configs = self._selected_scan_configs(deep_copy=True)

        if not configs:
            self._clear_stats_layout()
            self.scan_stats_layout.addStretch()
            return

        self._meta_stats_by_label = {}
        self._meta_stats_errors = {}
        ffmpeg_folder = self.ffmpeg_path_edit.text().strip()
        for config in configs:
            label = str(config.get("label", ""))
            self._meta_stats_by_label[label] = None
            db_path = Path(self.state.get_db_path(config))
            if not db_path.is_file():
                continue
            worker = SettingsMetaStatsWorker(
                ffmpeg_folder,
                str(db_path),
                generation,
                label,
                db_service=self.db_service,
            )
            self._meta_stats_workers.add(worker)
            retain_background_worker(worker)
            worker.completed.connect(self._on_meta_stats_loaded)
            worker.failed.connect(self._on_meta_stats_failed)
            worker.cancelled.connect(self._on_meta_stats_cancelled)
            worker.finished.connect(self._on_meta_stats_worker_finished)
            worker.finished.connect(worker.deleteLater)
            worker.start()
        self._display_scan_stats(configs)

    def _on_meta_stats_loaded(
        self, generation: int, label: str, stats: FfprobeStats | None
    ) -> None:
        if generation != self._stats_request_generation:
            return
        self._meta_stats_by_label[label] = stats
        self._meta_stats_errors.pop(label, None)
        self._display_scan_stats(self._get_display_configs())

    def _on_meta_stats_failed(self, generation: int, label: str, error: str) -> None:
        if generation != self._stats_request_generation:
            return
        self._meta_stats_by_label[label] = None
        self._meta_stats_errors[label] = error
        self._display_scan_stats(self._get_display_configs())

    def _on_meta_stats_cancelled(self, generation: int, label: str) -> None:
        if generation != self._stats_request_generation:
            return
        self._meta_stats_by_label[label] = None
        self._display_scan_stats(self._get_display_configs())

    def _on_meta_stats_worker_finished(self) -> None:
        worker = self.sender()
        if isinstance(worker, SettingsMetaStatsWorker):
            self._meta_stats_workers.discard(worker)

    def _on_worker_stats_updated(self, label: str, stats: FfprobeStats) -> None:
        self._meta_stats_by_label[label] = stats
        self._display_scan_stats(self._get_display_configs())

    def _get_display_configs(self) -> list[dict[str, str]]:
        target = self.scan_target_combo.currentText()
        if target == self.lang.ui.settings.meta.scan_all:
            return list(self.state.media_configs)
        return [
            config
            for config in self.state.media_configs
            if config.get("label") == target
        ]

    def _display_scan_stats(self, configs: list[dict[str, str]]) -> None:
        self._clear_stats_layout()

        errors = [
            (
                str(config.get("label", "")),
                self._meta_stats_errors[str(config.get("label", ""))],
            )
            for config in configs
            if str(config.get("label", "")) in self._meta_stats_errors
        ]
        available = [
            self._meta_stats_by_label.get(str(config.get("label", "")))
            for config in configs
        ]
        available = [item for item in available if item is not None]

        if not available:
            self._display_meta_stats_errors(errors)
            self.scan_stats_layout.addStretch()
            return

        totals = {
            "fa6s.database": sum(item.probed_files for item in available),
            "fa6s.video": sum(item.video_streams for item in available),
            "fa6s.music": sum(item.audio_streams for item in available),
            "fa6s.closed-captioning": sum(item.subtitle_streams for item in available),
        }
        latest_scan = max(
            (item.last_probed for item in available if item.last_probed),
            default=None,
        )
        totals["fa6s.clock"] = self._format_last_probed(latest_scan)

        icon_tooltips = {
            "fa6s.database": self.lang.ui.settings.meta.probed_files,
            "fa6s.video": self.lang.ui.settings.meta.video_streams,
            "fa6s.music": self.lang.ui.settings.meta.audio_streams,
            "fa6s.closed-captioning": self.lang.ui.settings.meta.subtitle_streams,
            "fa6s.clock": self.lang.ui.settings.meta.last_probed.format(
                date=self._format_last_probed_tooltip(latest_scan)
            ),
        }

        for i, (icon_name, count) in enumerate(totals.items()):
            pair_layout = QHBoxLayout()
            pair_layout.setContentsMargins(0, 0, 0, 0)
            pair_layout.setSpacing(1)
            pair_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            val_str = f"{count:,}" if isinstance(count, int) else str(count)
            lbl = QLabel(val_str, parent=self)
            lbl.setObjectName(f"meta_stats_val_{i}")
            lbl.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            lbl.setStyleSheet(APP_THEME.label_qss("secondary"))
            self._apply_scan_stats_font(lbl)
            if icon_name != "fa6s.clock":
                lbl.setFixedWidth(50)
            pair_layout.addWidget(lbl)

            icon_lbl = QLabel(parent=self)
            icon_lbl.setObjectName(f"meta_stats_icon_{i}")
            icon_lbl.setStyleSheet(APP_THEME.label_qss("secondary"))
            icon_lbl.setPixmap(
                APP_THEME.icon(icon_name, color=APP_THEME.text_color).pixmap(16, 16)
            )
            icon_lbl.setToolTip(icon_tooltips.get(icon_name, ""))
            if icon_name == "fa6s.clock":
                lbl.setToolTip(icon_tooltips.get(icon_name, ""))
            pair_layout.addWidget(icon_lbl)

            self.scan_stats_layout.addLayout(pair_layout)

            if i < len(totals) - 1:
                self.scan_stats_layout.addSpacing(8)

        if len(available) < len(configs):
            partial_label = QLabel(
                self.lang.ui.settings.meta.partial_metadata.format(
                    available=len(available), total=len(configs)
                ),
                parent=self,
            )
            partial_label.setStyleSheet(APP_THEME.label_qss("secondary"))
            self.scan_stats_layout.addWidget(partial_label)

        self._display_meta_stats_errors(errors)

        self.scan_stats_layout.addStretch()

    def _display_meta_stats_errors(self, errors: list[tuple[str, str]]) -> None:
        for label, error in errors:
            error_label = QLabel(
                self.lang.ui.settings.meta.unable_to_load_stats.format(
                    error=f"{label}: {error}"
                ),
                parent=self,
            )
            error_label.setWordWrap(True)
            error_label.setStyleSheet(APP_THEME.label_qss("secondary"))
            self.scan_stats_layout.addWidget(error_label)

    def _apply_scan_stats_font(self, label: QLabel) -> None:
        label.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 4))
        if label.objectName() == "meta_stats_val_4":
            label.setFixedWidth(max(110, label.sizeHint().width()))

    def _load_from_state(self) -> None:
        # Block signals while loading to avoid marking the tab as dirty
        self.ffmpeg_path_edit.blockSignals(True)
        try:
            self.ffmpeg_path_edit.setText(self.state.ffmpeg_path)
            self._validate_ffmpeg_path()
        finally:
            self.ffmpeg_path_edit.blockSignals(False)
        self._populate_scan_targets()
        self._refresh_scan_stats()

    # ---- Persistence ----

    def _save_meta_settings(self) -> bool:
        self.state.ffmpeg_path = self.ffmpeg_path_edit.text().strip()
        if not self._save_with_feedback(self.state.save_media):
            return False
        self.reset_save_button()
        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Meta Settings Saved",
                description="Meta settings were saved.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        return True

    def reset_settings(self) -> None:
        """Reset Meta settings to defaults."""
        self.state.load_media()
        self._load_from_state()
        self.reset_save_button()
        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Meta Settings Reset",
                description="Meta settings were reset to defaults.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    # ---- Theme ----

    def apply_theme(self) -> None:
        super().apply_theme()
        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self.setFont(font)
        for label in self.findChildren(QLabel):
            if label.objectName().startswith("meta_stats_val_"):
                self._apply_scan_stats_font(label)
        self.ffmpeg_download_link.setStyleSheet(
            APP_THEME.link_label_qss(APP_THEME.config.color_status_link)
        )

    # ---- Lifecycle ----

    def refresh_scan_targets(self) -> None:
        """Repopulate the scan target dropdown when media configs change."""
        self._populate_scan_targets()
        self._refresh_scan_stats()
