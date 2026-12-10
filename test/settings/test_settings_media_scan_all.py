from __future__ import annotations

import threading
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QThread

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_media_folder_browser_section import (
    SettingsMediaFolderBrowserSection,
)
from MyVideoExplorer.settings.settings_media_tab import SettingsMediaTab
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    retain_background_worker,
)


class _InterruptibleWorker(QThread):
    def __init__(self) -> None:
        super().__init__()
        self.started_event = threading.Event()
        self.interruption_seen = threading.Event()

    def run(self) -> None:
        self.started_event.set()
        while not self.isInterruptionRequested():
            self.msleep(5)
        self.interruption_seen.set()


class TestSettingsMediaScanAll:
    @pytest.fixture
    def media_tab(self, qtbot, tmp_path):
        folder1 = tmp_path / "movies"
        folder1.mkdir()
        folder2 = tmp_path / "tv"
        folder2.mkdir()

        mock_state = MagicMock()
        mock_state.media_configs = [
            {"label": "Movies", "path": str(folder1)},
            {"label": "TV", "path": str(folder2)},
        ]
        mock_state.db_enabled.return_value = True
        mock_state.validate_media_configs.return_value = []
        mock_state.ffmpeg_path = ""
        mock_state.get_db_path.return_value = str(tmp_path / "media.db")

        mock_log = MagicMock()
        mock_file_util = MagicMock()

        tab = SettingsMediaTab(mock_state, mock_log, mock_file_util, LangEn())
        qtbot.addWidget(tab)
        return tab

    def test_scan_all_button_exists_and_state(self, media_tab):
        assert hasattr(media_tab, "scan_all_btn")
        assert media_tab.scan_all_btn.text() == "Scan All"
        assert media_tab.scan_all_btn.isEnabled()
        sections = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )
        assert sections
        assert all(not section.scan_btn.icon().isNull() for section in sections)

    def test_media_edit_should_remain_draft_when_meta_settings_are_saved(
        self, media_tab
    ):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        media_tab._on_config_changed(section.media_config, "label", "Draft Movies")

        assert media_tab.state.media_configs[0]["label"] == "Movies"
        media_tab.meta_tab.ffmpeg_path_edit.setText("draft ffmpeg")
        media_tab.meta_tab._save_meta_settings()

        assert media_tab.state.media_configs[0]["label"] == "Movies"

    def test_media_row_should_remain_editable_after_meta_reset(self, media_tab):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        saved_configs = deepcopy(media_tab.state.media_configs)

        def reload_saved_media():
            media_tab.state.media_configs = deepcopy(saved_configs)
            media_tab.state._db_enabled = True
            media_tab.state.ffmpeg_path = "saved-ffmpeg"

        media_tab.state.load_media.side_effect = reload_saved_media
        media_tab.meta_tab.ffmpeg_path_edit.setText("unsaved-ffmpeg")
        media_tab.meta_tab.reset_settings()
        section.label_edit.setText("Edited After Reset")

        media_tab._save_media_settings()

        assert media_tab.state.media_configs[0]["label"] == "Edited After Reset"

    def test_active_scan_should_reject_media_mutations_and_preserve_rows(
        self, media_tab, monkeypatch
    ):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        worker = MagicMock()
        worker.isRunning.return_value = True
        section.worker = worker
        sections_before = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )
        monkeypatch.setattr(
            "MyVideoExplorer.settings.settings_media_tab.QMessageBox.warning",
            lambda *_args: None,
        )

        media_tab._add_folder()
        media_tab._remove_folder(section.media_config)
        media_tab.reset_settings()
        media_tab._save_media_settings()
        media_tab._on_import_data_ready(
            SimpleNamespace(media_configs=[], db_enabled=False)
        )

        sections_after = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )
        assert sections_after == sections_before
        assert [config["label"] for config in media_tab.media_configs] == [
            "Movies",
            "TV",
        ]
        assert [config["label"] for config in media_tab.state.media_configs] == [
            "Movies",
            "TV",
        ]
        media_tab.state.load_media.assert_not_called()
        media_tab.state.save_media.assert_not_called()

    def test_scan_lifecycle_should_lock_and_restore_media_controls(
        self, media_tab, qtbot
    ):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        worker = MagicMock()
        worker.isRunning.return_value = True
        section.worker = worker

        section.scan_started.emit()

        assert not section.label_edit.isEnabled()
        assert not media_tab.add_folder_btn.isEnabled()
        assert not media_tab.scan_all_btn.isEnabled()

        worker.isRunning.return_value = False
        section.scan_finished.emit()
        qtbot.waitUntil(section.label_edit.isEnabled)

        assert media_tab.add_folder_btn.isEnabled()
        assert media_tab.scan_all_btn.isEnabled()

    def test_individual_scan_should_validate_all_media_names_before_start(
        self, media_tab, monkeypatch
    ):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        media_tab.state.validate_media_configs.return_value = [
            "Media names must be unique."
        ]
        monkeypatch.setattr(
            "MyVideoExplorer.settings.settings_media_folder_browser_section.QMessageBox.warning",
            lambda *_args: None,
        )

        started = section._start_scan(
            section.media_config, section.scan_btn, section.progress_bar
        )

        assert started is False
        assert section.worker is None
        media_tab.state.validate_media_configs.assert_called_once_with(
            media_tab.media_configs
        )

    def test_cancelled_scan_should_not_emit_library_scan_success(
        self, media_tab, qtbot
    ):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        section._scan_cancelled = True

        with qtbot.assertNotEmitted(section.scan_succeeded):
            section._on_scan_finished()

    def test_closing_media_tab_should_interrupt_and_retain_scan_worker(
        self, media_tab, qtbot
    ):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        worker = _InterruptibleWorker()
        worker.setParent(section)
        retain_background_worker(worker)
        section.worker = worker
        section._scan_active = True
        worker.start()
        qtbot.waitUntil(worker.started_event.is_set)
        media_tab.show()
        qtbot.waitExposed(media_tab)

        media_tab.close()
        qtbot.waitUntil(lambda: not worker.isRunning())
        worker.wait()

        assert worker.interruption_seen.is_set()
        assert worker.parent() is None

    def test_media_scan_timeout_uses_app_setting(self, media_tab):
        media_tab.state.scan_media_timeout_seconds = 60
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]

        assert section.scan_timeout_seconds() == 60

    def test_scan_all_sequential_execution(self, media_tab, monkeypatch):
        sections = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )
        assert len(sections) == 2
        sec1, sec2 = sections
        started: list[SettingsMediaFolderBrowserSection] = []
        visible_progress_bars = []
        monkeypatch.setattr(
            media_tab.folder_scroll_area,
            "ensureWidgetVisible",
            lambda widget, xmargin=50, ymargin=50: visible_progress_bars.append(
                (widget, xmargin, ymargin)
            ),
        )
        monkeypatch.setattr(sec1, "start_scan", lambda: started.append(sec1) or True)
        monkeypatch.setattr(sec2, "start_scan", lambda: started.append(sec2) or True)

        # Click Scan All
        media_tab._on_scan_all_clicked()

        # Should be disabled and scanning 1 of 2
        assert not media_tab.scan_all_btn.isEnabled()
        assert "Scanning 1 of 2" in media_tab.scan_all_btn.text()
        assert started == [sec1]
        assert visible_progress_bars == [(sec1.progress_bar, 12, 24)]

        # Section 1 finishes
        sec1.scan_finished.emit()

        # Should now be scanning 2 of 2
        assert not media_tab.scan_all_btn.isEnabled()
        assert "Scanning 2 of 2" in media_tab.scan_all_btn.text()
        assert started == [sec1, sec2]
        assert visible_progress_bars[-1] == (sec2.progress_bar, 12, 24)

        # Section 2 finishes
        sec2.scan_finished.emit()

        # Should be re-enabled and text reset
        assert media_tab.scan_all_btn.isEnabled()
        assert media_tab.scan_all_btn.text() == "Scan All"

    def test_scan_all_advances_after_start_failure(self, media_tab, monkeypatch):
        sections = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )
        sec1, sec2 = sections
        started: list[SettingsMediaFolderBrowserSection] = []
        monkeypatch.setattr(sec1, "start_scan", lambda: started.append(sec1) or False)
        monkeypatch.setattr(sec2, "start_scan", lambda: started.append(sec2) or True)

        media_tab._on_scan_all_clicked()

        assert started == [sec1, sec2]
        assert "Scanning 2 of 2" in media_tab.scan_all_btn.text()
        assert not media_tab.scan_all_btn.isEnabled()

        sec2.scan_finished.emit()

        assert media_tab.scan_all_btn.isEnabled()
        assert media_tab.scan_all_btn.text() == "Scan All"

    def test_scan_all_button_shows_stalled_status(self, media_tab, monkeypatch):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        monkeypatch.setattr(section, "start_scan", lambda: True)

        media_tab._on_scan_all_clicked()
        section.scan_stalled.emit()

        assert "Stopping stalled scan 1 of 2" in media_tab.scan_all_btn.text()

    def test_scan_stall_timeout_requests_cooperative_stop(self, media_tab):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]
        worker = MagicMock()
        worker.isRunning.return_value = True
        section.worker = worker

        section._on_scan_stalled()

        worker.requestInterruption.assert_called_once_with()
        assert section.scan_btn.text() == "Stopping..."
        assert section.progress_bar.isTextVisible()
        assert "120 seconds" in section.progress_bar.format()

    def test_start_scan_reports_preflight_failure(self, media_tab, monkeypatch):
        section = media_tab.folder_nav_content.findChildren(
            SettingsMediaFolderBrowserSection
        )[0]

        def fail_rename(_media_config):
            raise ValueError("Database name conflict")

        monkeypatch.setattr(section, "_rename_db_file_if_needed", fail_rename)
        monkeypatch.setattr(
            "MyVideoExplorer.settings.settings_media_folder_browser_section.QMessageBox.critical",
            lambda *_args: None,
        )

        assert section.start_scan() is False
