from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.app.app_version import (
    __version__ as app_version,
)
from MyVideoExplorer.app.app_version import (
    format_version_for_display,
)
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_base_tab import SettingsBaseTab
from MyVideoExplorer.settings.settings_export_worker import SettingsExportWorker
from MyVideoExplorer.settings.settings_import_worker import SettingsImportWorker
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.settings.settings_tags_import_worker import (
    SettingsTagsImportWorker,
)
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    retain_background_worker,
)
from MyVideoExplorer.settings.tag_import_result import TagImportResult
from MyVideoExplorer.settings.tags_export_payload import TagsExportPayload
from MyVideoExplorer.tag_cloud.tag_cloud_settings import TagCloudSettings
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.widgets.buttons.action_button import ActionButton


class SettingsTagsTab(SettingsBaseTab):
    """Settings tab for managing tags, with export and import support."""

    def __init__(
        self,
        state: SettingsState,
        log_util: LogUtil,
        lang: LangEn,
        tag_store: DbTags | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(log_util, parent)
        self.state = state
        self.lang = lang
        self.tag_store = tag_store
        self.tag_cloud_settings = TagCloudSettings(state, tag_store, self, lang=lang)

        self._export_worker: SettingsExportWorker | None = None
        self._import_worker: SettingsImportWorker | None = None
        self._import_persist_worker: SettingsTagsImportWorker | None = None
        self._import_persist_error: str | None = None
        self._import_parse_finished = False
        self._import_persistence_finished = False
        self._import_cancelled = False
        self._export_btn: ActionButton
        self._import_btn: ActionButton
        self._progress_bar: QProgressBar | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(self.tag_cloud_settings)
        layout.addStretch(1)

        # --- Add export/import buttons to the tag cloud controls row ---
        self._export_btn = ActionButton(
            self,
            icon_name="fa6s.file-export",
            tooltip=self.lang.ui.settings.tags.export_tooltip,
        )
        self._export_btn.clicked.connect(self._on_export_clicked)
        self.tag_cloud_settings.cloud.add_control_widget(self._export_btn)

        self._import_btn = ActionButton(
            self,
            icon_name="fa6s.file-import",
            tooltip=self.lang.ui.settings.tags.import_tooltip,
        )
        self._import_btn.clicked.connect(self._on_import_clicked)
        self.tag_cloud_settings.cloud.add_control_widget(self._import_btn)

    # ---- Export / Import ----

    def _on_export_clicked(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            self.lang.ui.settings.tags.export_title,
            FileUtils.normalize_path(
                Path(
                    QStandardPaths.writableLocation(
                        QStandardPaths.StandardLocation.DownloadLocation
                    )
                )
                / "tags_export.json"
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
        """Build the JSON payload for exporting all tags."""
        tags = self._get_tags()
        return {"app_version": format_version_for_display(app_version), "tags": tags}

    def _get_tags(self) -> list[dict[str, str]]:
        """Return the current list of tags from the tag store or state."""
        if self.tag_store is not None:
            return self.tag_store.list_tags()
        return list(self.state.tags)

    def _on_export_progress(self, current: int, total: int, label: str) -> None:
        self._show_progress(current, total)

    def _on_export_finished(self) -> None:
        self._hide_progress()
        self._export_worker = None
        self._set_export_import_enabled(True)
        QMessageBox.information(
            self,
            self.lang.ui.settings.tags.export_complete,
            self.lang.ui.settings.tags.export_complete_msg,
        )

    def _on_export_failed(self, error_msg: str) -> None:
        self._hide_progress()
        self._export_worker = None
        self._set_export_import_enabled(True)
        QMessageBox.critical(self, self.lang.ui.settings.tags.export_failed, error_msg)

    def _on_export_cancelled(self) -> None:
        self._hide_progress()
        self._export_worker = None
        self._set_export_import_enabled(True)

    def _on_import_clicked(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            self.lang.ui.settings.tags.import_title,
            "",
            "JSON Files (*.json)",
        )
        if not file_path:
            return
        self._import_persist_error = None
        self._import_parse_finished = False
        self._import_persistence_finished = False
        self._import_cancelled = False
        self._set_export_import_enabled(False)
        worker = SettingsImportWorker(Path(file_path), TagsExportPayload)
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

    def _on_import_data_ready(self, data: TagsExportPayload) -> None:
        """Persist validated tags off-thread when a catalog store is present."""
        tags_data = tuple((tag.tag, tag.color) for tag in data.tags)
        if self.tag_store is not None:
            worker = SettingsTagsImportWorker(self.tag_store, tags_data)
            self._import_persist_worker = worker
            retain_background_worker(worker)
            worker.progress.connect(self._on_import_progress)
            worker.completed.connect(self._on_import_persist_finished)
            worker.cancelled.connect(self._on_import_persist_cancelled)
            worker.start()
            return

        try:
            self._import_to_state(
                [{"tag": name, "color": color} for name, color in tags_data]
            )
        except Exception as error:  # noqa: BLE001 - UI must survive persist failures
            self._import_persist_error = str(error)
            if self.log_util is not None:
                self.log_util.error(f"Failed to save imported tags: {error}")
        finally:
            if hasattr(self.tag_cloud_settings, "refresh"):
                self.tag_cloud_settings.refresh()
            self._import_persistence_finished = True
            self._maybe_finish_import()

    def _on_import_persist_finished(self, result: TagImportResult) -> None:
        self._import_persist_worker = None
        self._import_persistence_finished = True
        if result.error:
            self._import_persist_error = result.error
        elif result.failed_tags:
            self._import_persist_error = (
                self.lang.ui.settings.tags.import_write_failed.format(
                    tags=", ".join(result.failed_tags)
                )
            )
        if result.tags is not None:
            self.state.set_tags(
                [{"tag": tag, "color": color} for tag, color in result.tags]
            )
        self._maybe_finish_import()

    def _on_import_persist_cancelled(self) -> None:
        self._import_persist_worker = None
        self._import_cancelled = True
        self._import_persistence_finished = True
        self._maybe_finish_import()

    def _import_to_state(self, tags_data: list[dict[str, Any]]) -> None:
        """Import tags into the in-memory state, treating duplicates as updates."""
        current = list(self.state.tags)
        current_map: dict[str, int] = {
            t["tag"].casefold(): i for i, t in enumerate(current)
        }
        for t in tags_data:
            name = t.get("tag", "").strip()
            color = t.get("color", "#808080")
            if not name:
                continue
            if name.casefold() in current_map:
                # Update existing tag
                idx = current_map[name.casefold()]
                current[idx] = {"tag": current[idx]["tag"], "color": color}
            else:
                # Add new tag
                current.append({"tag": name, "color": color})
                current_map[name.casefold()] = len(current) - 1
        self.state.set_tags(current)

    def _on_import_finished(self) -> None:
        self._import_worker = None
        self._import_parse_finished = True
        self._maybe_finish_import()

    def _maybe_finish_import(self) -> None:
        if not self._import_parse_finished or not self._import_persistence_finished:
            return
        self._hide_progress()
        self._import_worker = None
        self._set_export_import_enabled(True)
        if not self._import_cancelled:
            if self._import_persist_error:
                QMessageBox.critical(
                    self,
                    self.lang.ui.settings.tags.import_failed,
                    self._import_persist_error,
                )
            else:
                QMessageBox.information(
                    self,
                    self.lang.ui.settings.tags.import_complete,
                    self.lang.ui.settings.tags.import_complete_msg,
                )
        self._import_persist_error = None

    def _on_import_failed(self, error_msg: str) -> None:
        self._import_persist_error = error_msg
        self._import_parse_finished = True
        self._import_persistence_finished = True
        self._maybe_finish_import()

    def _on_import_cancelled(self) -> None:
        self._import_worker = None
        self._import_parse_finished = True
        self._import_cancelled = True
        if self._import_persist_worker is None:
            self._import_persistence_finished = True
        else:
            self._import_persist_worker.requestInterruption()
        self._maybe_finish_import()

    def _set_export_import_enabled(self, enabled: bool) -> None:
        self._export_btn.setEnabled(enabled)
        self._import_btn.setEnabled(enabled)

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

    def apply_theme(self) -> None:
        super().apply_theme()
        self.setStyleSheet(APP_THEME.container_qss())

    def closeEvent(self, event) -> None:
        for worker in (
            self._export_worker,
            self._import_worker,
            self._import_persist_worker,
        ):
            if worker is not None and worker.isRunning():
                worker.requestInterruption()
        super().closeEvent(event)
