from __future__ import annotations

import datetime as dt
from copy import deepcopy
from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.app_version import (
    __version__ as app_version,
)
from MyVideoExplorer.app.app_version import (
    format_version_for_display,
)
from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.compare.compare_tab import CompareTab
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.media.media_export_payload import MediaExportPayload
from MyVideoExplorer.settings.media.settings_media_folder_browser_section import (
    SettingsMediaFolderBrowserSection,
)
from MyVideoExplorer.settings.media.settings_meta_tab import SettingsMetaTab
from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.settings.settings_export_worker import SettingsExportWorker
from MyVideoExplorer.settings.settings_import_worker import SettingsImportWorker
from MyVideoExplorer.settings.settings_state import (
    DEFAULT_SCAN_MEDIA_OPTION,
    DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS,
    SCAN_MEDIA_OPTION_NEW_ONLY,
    SCAN_MEDIA_OPTION_RESCAN_ALL,
    SCAN_MEDIA_TIMEOUT_OPTIONS,
    SettingsState,
)
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    retain_background_worker,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.widgets.buttons.action_button import ActionButton
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox


class SettingsMediaTab(SettingsBaseTab):
    root_folders_changed = Signal(object)
    library_scan_succeeded = Signal(dict)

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
        self.nfo_util = NfoParseUtil(file_util, log_util)
        self.media_configs = deepcopy(self.state.media_configs)
        self._db_enabled_draft = bool(self.state.db_enabled())
        self._scan_media_option_draft = SettingsState._validated_scan_media_option(
            getattr(self.state, "scan_media_option", DEFAULT_SCAN_MEDIA_OPTION)
        )

        self._export_worker: SettingsExportWorker | None = None
        self._import_worker: SettingsImportWorker | None = None
        self._media_file_operation_active = False
        self._import_apply_rejected = False
        self._closing = False
        self._scan_all_current_section: SettingsMediaFolderBrowserSection | None = None
        self._export_btn: ActionButton
        self._import_btn: ActionButton
        self._progress_bar: QProgressBar | None = None

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 8, 0, 0)
        self._layout.setSpacing(0)

        # Separator line above sub-tabs
        separator = QFrame(self)
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        self._layout.addWidget(separator)

        self.tab_widget = QTabWidget(self)
        self._layout.addWidget(self.tab_widget)

        # Media sub-tab (existing content)
        self.media_tab = QWidget()
        self.media_scroll = QScrollArea(self.media_tab)
        self.media_scroll.setWidgetResizable(True)
        self.media_scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        media_layout = QVBoxLayout(self.media_tab)
        media_layout.setContentsMargins(0, 0, 0, 0)
        media_layout.setSpacing(0)
        media_layout.addWidget(self.media_scroll)

        self.main_widget = QWidget(self)
        self.content_layout = QVBoxLayout(self.main_widget)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(15)

        self.folder_nav_group = QGroupBox()
        self.folder_nav_layout = QFormLayout()

        self._build_ui()
        self.content_layout.addStretch()

        self.media_scroll.setWidget(self.main_widget)
        self.tab_widget.addTab(self.media_tab, "Media")

        # Meta sub-tab (new ffmpeg scan config)
        self.meta_tab = SettingsMetaTab(
            self.state,
            log_util,
            file_util,
            self.lang,
            db_service=self.db_service,
        )
        self.meta_tab.scan_activity_changed.connect(
            lambda _active: self._on_media_scan_state_changed()
        )
        self.tab_widget.addTab(self.meta_tab, "Meta")

        # Compare sub-tab (media comparison)
        self.compare_tab: CompareTab | None = None
        self._on_media_scan_state_changed()

    def set_compare_tab(self, compare_tab: CompareTab) -> None:
        """Set the compare tab and add it to the tab widget.

        Args:
            compare_tab: The compare tab widget.
        """
        self.compare_tab = compare_tab
        self.tab_widget.addTab(self.compare_tab, "Compare")
        self._on_media_scan_state_changed()

    def _build_ui(self) -> None:
        # Dropdown
        db_dropdown_layout = QHBoxLayout()
        db_dropdown_layout.setContentsMargins(0, 0, 0, 0)
        db_dropdown_layout.setSpacing(5)
        lbl_db = QLabel(self.lang.ui.settings.media.use_local_db, parent=self)
        db_dropdown_layout.addWidget(lbl_db)
        self.db_enabled_dropdown = SelectComboBox(self)
        self.db_enabled_dropdown.addItems(
            [self.lang.ui.settings.media.yes, self.lang.ui.settings.media.no]
        )
        self.db_enabled_dropdown.setCurrentText(
            self.lang.ui.settings.media.yes
            if self._db_enabled_draft
            else self.lang.ui.settings.media.no
        )
        self.db_enabled_dropdown.currentIndexChanged.connect(
            self._on_db_enabled_changed
        )
        self.db_enabled_dropdown.currentIndexChanged.connect(self._on_setting_changed)
        db_dropdown_layout.addWidget(self.db_enabled_dropdown)

        lbl_scan_option = QLabel(
            self.lang.ui.settings.media.scan_media_option, parent=self
        )
        db_dropdown_layout.addWidget(lbl_scan_option)
        self.scan_media_option_combo = SelectComboBox(self)
        self.scan_media_option_combo.addItem(
            self.lang.ui.settings.media.scan_new_only,
            SCAN_MEDIA_OPTION_NEW_ONLY,
        )
        self.scan_media_option_combo.addItem(
            self.lang.ui.settings.media.rescan_all,
            SCAN_MEDIA_OPTION_RESCAN_ALL,
        )
        self.scan_media_option_combo.setCurrentIndex(
            self.scan_media_option_combo.findData(self._scan_media_option_draft)
        )
        self.scan_media_option_combo.currentIndexChanged.connect(
            self._on_scan_media_option_changed
        )
        db_dropdown_layout.addWidget(self.scan_media_option_combo)
        db_dropdown_layout.addStretch()

        self.scan_all_btn = ActionButton(
            self,
            icon_name="fa6s.rotate",
            tooltip=self.lang.ui.settings.media.scan_all_tooltip,
            text=self.lang.ui.settings.media.scan_all,
        )
        self.scan_all_btn.clicked.connect(self._on_scan_all_clicked)
        db_dropdown_layout.addWidget(self.scan_all_btn)

        self._export_btn = ActionButton(
            self,
            icon_name="fa6s.file-export",
            tooltip=self.lang.ui.settings.media.export_tooltip,
        )
        self._export_btn.clicked.connect(self._on_export_clicked)
        db_dropdown_layout.addWidget(self._export_btn)

        self._import_btn = ActionButton(
            self,
            icon_name="fa6s.file-import",
            tooltip=self.lang.ui.settings.media.import_tooltip,
        )
        self._import_btn.clicked.connect(self._on_import_clicked)
        db_dropdown_layout.addWidget(self._import_btn)
        self.scan_toolbar_layout = db_dropdown_layout

        self.content_layout.addLayout(db_dropdown_layout)

        self._update_db_tooltip()

        self.folder_nav_group = QGroupBox(self.lang.ui.settings.media.media_folders)
        self.folder_nav_group.setFont(
            QFont(APP_THEME.font_family, APP_THEME.font_size - 2)
        )
        folder_layout = QVBoxLayout()
        self.folder_nav_group.setLayout(folder_layout)
        folder_layout.setContentsMargins(0, 0, 0, 0)

        self.folder_nav_content = QWidget(self)
        self.folder_nav_layout = QFormLayout(self.folder_nav_content)

        # Header for the media sections
        header = QHBoxLayout()
        header.setContentsMargins(10, 0, 10, 0)
        for text in [
            self.lang.ui.settings.media.name_header,
            "",
            self.lang.ui.settings.media.type_header,
            self.lang.ui.settings.media.icon_header,
        ]:
            if text:
                label = QLabel(text, parent=self)
                label.setStyleSheet(APP_THEME.label_qss("secondary"))
                label.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 1))
                label.setContentsMargins(10, 0, 30, 0)
                header.addWidget(label)
            else:
                spacer = QWidget(self.folder_nav_content)
                spacer.setSizePolicy(
                    QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
                )
                header.addWidget(spacer)
        folder_layout.addLayout(header)

        line = QFrame(self)
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(APP_THEME.separator_line_qss())
        folder_layout.addWidget(line)

        self.folder_scroll_area = QScrollArea(self)
        self.folder_scroll_area.setWidgetResizable(True)
        self.folder_scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)
        self.folder_scroll_area.setWidget(self.folder_nav_content)

        folder_layout.addWidget(self.folder_scroll_area)

        self.folder_scroll_area.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.folder_nav_group.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        self.content_layout.addWidget(self.folder_nav_group, 1)

        self._refresh_folder_nav_settings()

        self.content_layout.addStretch()

        save_btn_container = QWidget(self)
        save_btn_layout = QHBoxLayout(save_btn_container)
        save_btn_layout.setContentsMargins(20, 15, 20, 15)

        self.reset_btn = self._build_reset_button(
            self.lang.ui.settings.media.reset_btn, self.reset_settings
        )

        self.add_folder_btn = QPushButton(
            self.lang.ui.settings.media.add_media_folder, parent=self
        )
        self.add_folder_btn.clicked.connect(self._add_folder)

        self.save_btn = QPushButton(self.lang.ui.settings.media.save_btn, parent=self)
        self.save_btn.clicked.connect(self._save_media_settings)

        save_btn_layout.addWidget(self.reset_btn)
        save_btn_layout.addStretch()

        save_btn_layout.addStretch()
        save_btn_layout.addWidget(self.add_folder_btn)
        save_btn_layout.addStretch()
        save_btn_layout.addWidget(self.save_btn)
        self.content_layout.addWidget(
            save_btn_container,
            alignment=Qt.AlignmentFlag.AlignBottom,
        )

    # ---- Export / Import ----

    def _on_export_clicked(self) -> None:
        if self._warn_media_operation_in_progress():
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            self.lang.ui.settings.media.export_title,
            FileUtils.normalize_path(
                Path(
                    QStandardPaths.writableLocation(
                        QStandardPaths.StandardLocation.DownloadLocation
                    )
                )
                / "media_export.json"
            ),
            "JSON Files (*.json)",
        )
        if not file_path:
            return
        self._set_export_import_enabled(False)
        worker = SettingsExportWorker(
            deepcopy(self._build_export_data()), Path(file_path)
        )
        self._export_worker = worker
        retain_background_worker(worker)
        worker.progress.connect(self._on_export_progress)
        worker.completed.connect(self._on_export_finished)
        worker.cancelled.connect(self._on_export_cancelled)
        worker.failed.connect(self._on_export_failed)
        worker.start()

    def _build_export_data(self) -> dict[str, Any]:
        """Build the JSON payload for exporting media settings."""
        return {
            "app_version": format_version_for_display(app_version),
            "media_configs": [
                {
                    "label": config.get("label", ""),
                    "path": FileUtils.normalize_path(config.get("path", "")),
                    "icon": config.get("icon", "fa6s.folder"),
                    "media_type": config.get("media_type", "movie"),
                }
                for config in self.media_configs
            ],
            "db_enabled": self._db_enabled_draft,
        }

    def _on_export_progress(self, current: int, total: int, label: str) -> None:
        self._show_progress(current, total)

    def _on_export_finished(self) -> None:
        self._hide_progress()
        self._export_worker = None
        self._set_export_import_enabled(True)
        QMessageBox.information(
            self,
            self.lang.ui.settings.media.export_complete,
            self.lang.ui.settings.media.export_complete_msg,
        )

    def _on_export_failed(self, error_msg: str) -> None:
        self._hide_progress()
        self._export_worker = None
        self._set_export_import_enabled(True)
        QMessageBox.critical(self, self.lang.ui.settings.media.export_failed, error_msg)

    def _on_export_cancelled(self) -> None:
        self._hide_progress()
        self._export_worker = None
        self._set_export_import_enabled(True)

    def _on_import_clicked(self) -> None:
        if self._warn_media_operation_in_progress():
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            self.lang.ui.settings.media.import_title,
            "",
            "JSON Files (*.json)",
        )
        if not file_path:
            return
        self._import_apply_rejected = False
        self._set_export_import_enabled(False)
        worker = SettingsImportWorker(Path(file_path), MediaExportPayload)
        self._import_worker = worker
        retain_background_worker(worker)
        worker.progress.connect(self._on_import_progress)
        worker.data_ready.connect(self._on_import_data_ready)
        worker.failed.connect(self._on_import_failed)
        worker.completed.connect(self._on_import_finished)
        worker.cancelled.connect(self._on_import_cancelled)
        worker.start()

    def _on_import_progress(self, current: int, total: int, label: str) -> None:
        self._show_progress(current, total)

    def _on_import_data_ready(self, data: MediaExportPayload) -> None:
        """Apply the validated import data to the media settings."""
        if self._has_running_media_scans():
            self._import_apply_rejected = True
            QMessageBox.warning(
                self,
                self.lang.ui.settings.media.scan_in_progress_title,
                self.lang.ui.settings.media.scan_in_progress_message,
            )
            return
        # Convert struct items back to dicts for state storage
        media_configs = [
            {
                "label": cfg.label,
                "path": FileUtils.normalize_path(cfg.path),
                "icon": cfg.icon,
                "media_type": cfg.media_type,
            }
            for cfg in data.media_configs
        ]
        self.media_configs = media_configs
        self._db_enabled_draft = data.db_enabled
        self.db_enabled_dropdown.blockSignals(True)
        self.db_enabled_dropdown.setCurrentText(
            self.lang.ui.settings.media.yes
            if data.db_enabled
            else self.lang.ui.settings.media.no
        )
        self.db_enabled_dropdown.blockSignals(False)

        self._refresh_folder_nav_settings()
        self._on_setting_changed()

    def _on_import_finished(self) -> None:
        self._hide_progress()
        self._import_worker = None
        self._set_export_import_enabled(True)
        if self._import_apply_rejected:
            self._import_apply_rejected = False
            return
        QMessageBox.information(
            self,
            self.lang.ui.settings.media.import_complete,
            self.lang.ui.settings.media.import_complete_msg,
        )

    def _on_import_failed(self, error_msg: str) -> None:
        self._hide_progress()
        self._import_worker = None
        self._import_apply_rejected = False
        self._set_export_import_enabled(True)
        QMessageBox.critical(self, self.lang.ui.settings.media.import_failed, error_msg)

    def _on_import_cancelled(self) -> None:
        self._hide_progress()
        self._import_worker = None
        self._import_apply_rejected = False
        self._set_export_import_enabled(True)

    def _set_export_import_enabled(self, enabled: bool) -> None:
        self._media_file_operation_active = not enabled
        self._export_btn.setEnabled(enabled)
        self._import_btn.setEnabled(enabled)
        self._on_media_scan_state_changed()

    def _show_progress(self, current: int, total: int) -> None:
        if self._progress_bar is None:
            self._progress_bar = QProgressBar(self)
            layout = QVBoxLayout(self)
            layout.insertWidget(0, self._progress_bar)
        self._progress_bar.show()
        self._progress_bar.setMaximum(max(total, 1))
        self._progress_bar.setValue(current)

    def _hide_progress(self) -> None:
        if self._progress_bar is not None:
            self._progress_bar.hide()

    def reset_settings(self) -> None:
        """Reset settings for this tab."""
        if self._warn_media_operation_in_progress():
            return
        self.state.load_media()
        self.media_configs = deepcopy(self.state.media_configs)
        self._db_enabled_draft = bool(self.state.db_enabled())
        self._scan_media_option_draft = SettingsState._validated_scan_media_option(
            self.state.scan_media_option
        )
        self.db_enabled_dropdown.blockSignals(True)
        self.db_enabled_dropdown.setCurrentText(
            self.lang.ui.settings.media.yes
            if self._db_enabled_draft
            else self.lang.ui.settings.media.no
        )
        self.db_enabled_dropdown.blockSignals(False)
        self.scan_media_option_combo.blockSignals(True)
        self.scan_media_option_combo.setCurrentIndex(
            self.scan_media_option_combo.findData(self._scan_media_option_draft)
        )
        self.scan_media_option_combo.blockSignals(False)
        self._refresh_folder_nav_settings()
        self.reset_save_button()
        self.refresh_scan_targets()
        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Media Settings Reset",
                description="Media settings were reset to defaults.",
                flow=SignalFlow.USER_INPUT,
            )
        )

    def _on_db_enabled_changed(self, index: int) -> None:
        value = (
            self.db_enabled_dropdown.currentText() == self.lang.ui.settings.media.yes
        )
        self._db_enabled_draft = value

        self.state.settings_changed.emit(
            SignalPayload(
                data=value,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Use Local DB setting was changed.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        self._update_db_tooltip()
        self._on_media_scan_state_changed()
        self._on_setting_changed()

    def _on_scan_media_option_changed(self, index: int) -> None:
        self._scan_media_option_draft = SettingsState._validated_scan_media_option(
            self.scan_media_option_combo.itemData(index)
        )
        self._on_setting_changed()

    def _update_db_tooltip(self) -> None:
        has_db = self._db_enabled_draft
        if has_db:
            latest_date = None
            for media_config in self.media_configs:
                db_path = self.state.get_db_path(media_config)
                if Path(db_path).exists():
                    mtime = Path(db_path).stat().st_mtime
                    date = (
                        dt.datetime.fromtimestamp(mtime, tz=dt.UTC)
                        .astimezone()
                        .strftime("%Y-%m-%d")
                    )
                    if latest_date is None or date > latest_date:
                        latest_date = date

            latest_date_str = latest_date or "Unknown"
            self.db_enabled_dropdown.setToolTip(
                self.lang.ui.settings.media.db_enabled_tooltip.format(
                    date=latest_date_str
                )
            )
        else:
            self.db_enabled_dropdown.setToolTip(
                self.lang.ui.settings.media.db_disabled_tooltip
            )

    def _refresh_folder_nav_settings(self) -> None:
        if self._has_running_media_scans():
            return
        try:
            if self.folder_nav_layout is None:
                return
            _ = self.folder_nav_layout.rowCount()
        except RuntimeError:
            return

        while self.folder_nav_layout.rowCount() > 0:
            self.folder_nav_layout.removeRow(0)

        if not self.media_configs:
            msg = self.lang.ui.settings.media.no_media_folders_msg
            instr = QLabel(msg, parent=self)
            instr.setWordWrap(True)
            instr.setFont(QFont(APP_THEME.font_family, APP_THEME.font_size - 4))
            instr.setStyleSheet(APP_THEME.label_qss("small"))
            self.folder_nav_layout.addRow(instr)
            self._refresh_scan_all_button_state()
            return

        for i, media_config in enumerate(self.media_configs):
            browser = SettingsMediaFolderBrowserSection(
                media_config,
                self.state.get_db_path,
                self.file_util,
                self.nfo_util,
                scan_timeout_seconds=self._get_scan_timeout_seconds,
                validate_media_configs=lambda: self.state.validate_media_configs(
                    self.media_configs
                ),
                scan_new_only=lambda: (
                    self._scan_media_option_draft == SCAN_MEDIA_OPTION_NEW_ONLY
                ),
                db_service=self.db_service,
            )
            browser.config_changed.connect(self._on_config_changed)
            browser.remove_requested.connect(self._remove_folder)
            browser.scan_started.connect(self._on_media_scan_state_changed)
            browser.scan_finished.connect(self._on_media_section_scan_finished)
            browser.scan_succeeded.connect(self.library_scan_succeeded.emit)
            self.folder_nav_layout.addRow(browser)

        self._refresh_scan_all_button_state()
        self._on_media_scan_state_changed()

    def _sort_media_configs_by_name(self) -> None:
        self.media_configs.sort(
            key=lambda config: (
                not bool(str(config.get("label", "")).strip()),
                str(config.get("label", "")).strip().casefold(),
            )
        )

    def _has_running_media_scans(self, *, exclude_meta_scan: bool = False) -> bool:
        if getattr(self, "_scan_all_active", False):
            return True
        meta_tab = getattr(self, "meta_tab", None)
        if (
            not exclude_meta_scan
            and meta_tab is not None
            and getattr(meta_tab, "_scan_active", False)
        ):
            return True
        content = getattr(self, "folder_nav_content", None)
        if content is None:
            return False
        for section in content.findChildren(SettingsMediaFolderBrowserSection):
            if getattr(section, "_scan_active", False):
                return True
            worker = getattr(section, "worker", None)
            try:
                if worker is not None and worker.isRunning():
                    return True
            except RuntimeError:
                continue
        return False

    def _is_media_operation_locked(self, *, exclude_meta_scan: bool = False) -> bool:
        return self._has_running_media_scans(
            exclude_meta_scan=exclude_meta_scan
        ) or bool(getattr(self, "_media_file_operation_active", False))

    def _warn_media_operation_in_progress(self) -> bool:
        if not self._is_media_operation_locked():
            return False
        QMessageBox.warning(
            self,
            self.lang.ui.settings.media.scan_in_progress_title,
            self.lang.ui.settings.media.scan_in_progress_message,
        )
        return True

    def _on_media_scan_state_changed(self) -> None:
        if not hasattr(self, "folder_nav_content"):
            return
        scan_active = self._is_media_operation_locked()
        scans_allowed = self._db_enabled_draft and not scan_active
        meta_tab_allowed = (
            self._db_enabled_draft
            and not self._is_media_operation_locked(exclude_meta_scan=True)
        )
        for section in self.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        ):
            section.set_configuration_enabled(not scan_active)
            section.set_scan_allowed(scans_allowed)
        if hasattr(self, "add_folder_btn"):
            self.add_folder_btn.setEnabled(not scan_active)
        if hasattr(self, "db_enabled_dropdown"):
            self.db_enabled_dropdown.setEnabled(not scan_active)
        if hasattr(self, "scan_media_option_combo"):
            self.scan_media_option_combo.setEnabled(scans_allowed)
        for tab in (
            getattr(self, "meta_tab", None),
            getattr(self, "compare_tab", None),
        ):
            if tab is not None:
                tab_index = self.tab_widget.indexOf(tab)
                if tab_index >= 0:
                    tab_allowed = (
                        meta_tab_allowed if tab is self.meta_tab else scans_allowed
                    )
                    self.tab_widget.setTabEnabled(tab_index, tab_allowed)
        if self.save_btn is not None:
            self.save_btn.setEnabled(not scan_active)
        if self.reset_btn is not None:
            self.reset_btn.setEnabled(not scan_active and self.is_dirty)
        if hasattr(self, "scan_all_btn"):
            self.scan_all_btn.setEnabled(
                scans_allowed and self._has_valid_media_folders()
            )

    def _on_media_section_scan_finished(self) -> None:
        if self._closing:
            return
        QTimer.singleShot(0, self._on_media_scan_state_changed)

    def _get_scan_timeout_seconds(self) -> int:
        timeout = getattr(
            self.state, "scan_media_timeout_seconds", DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS
        )
        return (
            timeout
            if isinstance(timeout, int) and timeout in SCAN_MEDIA_TIMEOUT_OPTIONS
            else DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS
        )

    def _has_valid_media_folders(self) -> bool:
        for cfg in self.media_configs:
            p = cfg.get("path", "")
            if p and Path(p).is_dir():
                return True
        return False

    def _refresh_scan_all_button_state(self) -> None:
        if not hasattr(self, "scan_all_btn"):
            return
        if self._is_media_operation_locked():
            return
        self.scan_all_btn.setEnabled(
            self._db_enabled_draft and self._has_valid_media_folders()
        )

    def _on_scan_all_clicked(self) -> None:
        if not self._db_enabled_draft:
            return
        if self._warn_media_operation_in_progress():
            return
        sections = self.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )
        valid_sections = [
            s
            for s in sections
            if str(s.media_config.get("label", "")).strip()
            and str(s.media_config.get("path", ""))
            and Path(str(s.media_config.get("path", ""))).is_dir()
        ]

        if not valid_sections:
            QMessageBox.information(
                self,
                self.lang.ui.settings.media.scan_all,
                self.lang.ui.settings.media.scan_all_no_folders,
            )
            return

        self._scan_all_queue = list(valid_sections)
        self._scan_all_total = len(valid_sections)
        self._scan_all_current = 0
        self._scan_all_active = True
        self.scan_all_btn.setEnabled(False)
        self._on_media_scan_state_changed()
        self._run_next_scan_all()

    def _run_next_scan_all(self) -> None:
        if self._closing:
            self._scan_all_queue = []
            self._scan_all_current_section = None
            self._scan_all_active = False
            return
        if not getattr(self, "_scan_all_queue", None):
            self._scan_all_active = False
            self._scan_all_current_section = None
            self.scan_all_btn.setEnabled(self._has_valid_media_folders())
            self.scan_all_btn.setText(self.lang.ui.settings.media.scan_all)
            self.scan_all_btn.set_action_icon("fa6s.rotate")
            self._update_db_tooltip()
            self._on_media_scan_state_changed()
            return

        self._scan_all_current += 1
        section = self._scan_all_queue.pop(0)
        self.scan_all_btn.setText(
            self.lang.ui.settings.media.scanning.format(
                current=self._scan_all_current, total=self._scan_all_total
            )
        )
        self.folder_scroll_area.ensureWidgetVisible(section.progress_bar, 12, 24)
        self._scan_all_current_section = section
        section.scan_finished.connect(self._on_scan_all_section_finished)
        section.scan_stalled.connect(self._on_scan_all_section_stalled)
        if not section.start_scan():
            self._on_scan_all_section_finished()

    def _on_scan_all_section_finished(self) -> None:
        section = self._scan_all_current_section
        if section is not None:
            try:
                section.scan_finished.disconnect(self._on_scan_all_section_finished)
                section.scan_stalled.disconnect(self._on_scan_all_section_stalled)
            except RuntimeError:
                pass
            except TypeError:
                pass
        self._scan_all_current_section = None
        self._run_next_scan_all()

    def _on_scan_all_section_stalled(self) -> None:
        if not self._scan_all_active or self._closing:
            return
        self.scan_all_btn.setText(
            self.lang.ui.settings.media.stopping_stalled.format(
                current=self._scan_all_current, total=self._scan_all_total
            )
        )

    def _get_valid_media_paths(self) -> list[str]:
        valid_paths: list[str] = []
        for cfg in self.media_configs:
            p = cfg.get("path", "")
            if p:
                try:
                    real = FileUtils.normalize_path(p)
                except Exception:  # noqa: BLE001 - untrusted path config, skip invalid
                    continue
                if Path(real).is_dir():
                    valid_paths.append(real)
        return valid_paths

    def _on_config_changed(
        self, media_config: dict[str, Any], key: str, value: Any
    ) -> None:
        if media_config.get(key) == value:
            return
        if key == "label":
            media_config.setdefault("_previous_label", str(media_config.get(key, "")))
        media_config[key] = value
        self._on_setting_changed()
        if key == "label":
            for section in self.folder_nav_content.findChildren(
                SettingsMediaFolderBrowserSection
            ):
                section.apply_changes()

    def _on_folder_selected(
        self, value: str, folder_edit: QLineEdit, media_config: dict[str, Any]
    ) -> None:
        normalized_value = FileUtils.normalize_path(value)
        folder_edit.blockSignals(True)
        folder_edit.setText(normalized_value)
        folder_edit.blockSignals(False)
        media_config["path"] = normalized_value
        self._on_setting_changed()

    def _add_folder(self) -> None:
        if self._warn_media_operation_in_progress():
            return
        for section in self.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        ):
            section.apply_changes()

        new_config = {
            "label": "",
            "path": "",
            "icon": "fa6s.folder",
            "media_type": "movie",
        }
        self.media_configs.append(new_config)
        self._refresh_folder_nav_settings()
        self.refresh_scan_targets()

        self._on_setting_changed()

        QTimer.singleShot(
            100,
            lambda: self._click_new_folder_label(new_config),
        )
        self.highlight_save_button()

    def _click_new_folder_label(self, folder_config: dict[str, Any]) -> None:
        for section in self.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        ):
            if section.media_config is folder_config:
                self.folder_scroll_area.ensureWidgetVisible(section)
                section.label_edit.setFocus()
                section.label_edit.selectAll()
                return

    def _remove_folder(self, media_config: dict[str, Any]) -> None:
        if self._warn_media_operation_in_progress():
            return
        label = media_config.get("label", "")
        path = media_config.get("path", "")

        reply = QMessageBox.question(
            self,
            self.lang.ui.settings.media.confirm_removal,
            self.lang.ui.settings.media.confirm_removal_msg.format(
                label=label, path=path
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        if media_config in self.media_configs:
            self.media_configs.remove(media_config)

            self._refresh_folder_nav_settings()
            self.refresh_scan_targets()
            self._on_setting_changed()
            self.state.settings_changed.emit(
                SignalPayload(
                    data=None,
                    sender=self.__class__.__name__,
                    name="Settings Changed",
                    description="Media settings changed.",
                    flow=SignalFlow.COMPONENT_INTERACTION,
                )
            )

        self.highlight_save_button()

    def _rollback_media_db_renames(
        self,
        media_configs_before_rename: list[dict[str, Any]],
        media_configs_in_state_before_save: list[dict[str, Any]],
    ) -> OSError | ValueError | None:
        rollback_configs = deepcopy(self.media_configs)
        for config, original_config in zip(
            rollback_configs, media_configs_before_rename
        ):
            previous_label = str(original_config.get("_previous_label", "")).strip()
            current_label = str(config.get("label", "")).strip()
            if previous_label and previous_label != current_label:
                config["label"] = previous_label
                config["_previous_label"] = current_label

        rollback_error = None
        try:
            self.state.sync_db_file_names(rollback_configs)
        except (OSError, ValueError) as error:
            rollback_error = error
        finally:
            for config, original_config in zip(
                self.media_configs, media_configs_before_rename
            ):
                original_previous_label = original_config.get("_previous_label")
                if original_previous_label is None:
                    config.pop("_previous_label", None)
                else:
                    config["_previous_label"] = original_previous_label
            self.state.media_configs = deepcopy(media_configs_in_state_before_save)

        return rollback_error

    def _save_media_settings(self) -> bool:
        """Save only Media tab settings."""
        if self._warn_media_operation_in_progress():
            return False
        # Force apply changes from all browser sections
        sections = self.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )
        for widget in sections:
            widget.apply_changes()

        errors = self.state.validate_media_configs(self.media_configs)
        has_errors = isinstance(errors, list) and bool(errors)
        for widget in sections:
            widget.set_required_field_errors(has_errors)
        if isinstance(errors, list) and errors:
            QMessageBox.critical(
                self,
                self.lang.ui.settings.media.invalid_media_settings,
                "<br>".join(errors),
            )
            return False

        original_config_order = list(self.media_configs)
        self._sort_media_configs_by_name()
        config_order_changed = any(
            config is not original_config
            for config, original_config in zip(
                self.media_configs, original_config_order
            )
        )
        media_configs_in_state_before_save = deepcopy(self.state.media_configs)
        media_configs_before_rename = deepcopy(self.media_configs)
        try:
            self.state.sync_db_file_names(self.media_configs)
        except (OSError, ValueError) as exc:
            self.media_configs[:] = original_config_order
            QMessageBox.critical(
                self,
                self.lang.ui.settings.media.media_db_rename_error,
                str(exc),
            )
            return False

        self.state.media_configs = deepcopy(self.media_configs)
        self.state.set_db_enabled(self._db_enabled_draft)
        self.state.scan_media_option = self._scan_media_option_draft

        def save_media_with_rollback() -> None:
            try:
                self.state.save_media()
            except OSError as save_error:
                rollback_error = self._rollback_media_db_renames(
                    media_configs_before_rename, media_configs_in_state_before_save
                )
                if rollback_error is not None:
                    raise OSError(
                        f"{save_error} Media database rename rollback also failed: "
                        f"{rollback_error}"
                    ) from save_error
                raise

        if not self._save_with_feedback(save_media_with_rollback):
            self.media_configs[:] = original_config_order
            return False
        self.reset_save_button()
        if config_order_changed:
            self._refresh_folder_nav_settings()

        # Refresh Meta tab scan targets after saving
        self.refresh_scan_targets()

        paths = self._get_valid_media_paths()
        self.root_folders_changed.emit(
            SignalPayload(
                data=paths,
                sender=self.__class__.__name__,
                name="Root Folders Changed",
                description="Media root folders were updated.",
                flow=SignalFlow.USER_INPUT,
            )
        )

        self.saved.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Media Settings Saved",
                description="Media settings were saved.",
                flow=SignalFlow.USER_INPUT,
            )
        )
        self.state.settings_changed.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Media Settings Saved",
                description="Media settings were saved.",
                flow=SignalFlow.COMPONENT_INTERACTION,
            )
        )
        self._update_db_tooltip()
        return True

    def apply_theme(self) -> None:
        super().apply_theme()
        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self.setFont(font)
        if hasattr(self, "meta_tab"):
            self.meta_tab.apply_theme()

    def closeEvent(self, event) -> None:
        """Clean up workers on tab close."""
        self._closing = True
        self._scan_all_queue = []
        if self._export_worker is not None and self._export_worker.isRunning():
            self._export_worker.requestInterruption()
        if self._import_worker is not None and self._import_worker.isRunning():
            self._import_worker.requestInterruption()
        for section in self.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        ):
            for worker in (
                getattr(section, "worker", None),
                getattr(section, "_stats_worker", None),
            ):
                if worker is not None and worker.isRunning():
                    worker.requestInterruption()
        if self.meta_tab._current_worker is not None:
            self.meta_tab._closing = True
            if self.meta_tab._current_worker.isRunning():
                self.meta_tab._current_worker.requestInterruption()
        super().closeEvent(event)

    def refresh_scan_targets(self) -> None:
        """Repopulate the scan target dropdown in the Meta tab when media configs change."""
        if hasattr(self, "meta_tab"):
            self.meta_tab.refresh_scan_targets()
