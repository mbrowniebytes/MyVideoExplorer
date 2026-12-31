from __future__ import annotations

import os
import threading
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QLabel, QWidget

from MyVideoExplorer.db.models.ffprobe_stats import FfprobeStats
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.media.settings_meta_stats_worker import (
    SettingsMetaStatsWorker,
)
from MyVideoExplorer.settings.media.settings_meta_tab import SettingsMetaTab
from MyVideoExplorer.settings.settings_state import (
    SCAN_MEDIA_OPTION_NEW_ONLY,
    SCAN_MEDIA_OPTION_RESCAN_ALL,
)
from MyVideoExplorer.theme.theme import APP_THEME


@pytest.fixture
def meta_tab(qtbot, tmp_path, monkeypatch):
    configs = [
        {"label": "Movies", "path": str(tmp_path / "movies")},
        {"label": "TV", "path": str(tmp_path / "tv")},
    ]
    state = MagicMock()
    state.media_configs = configs
    state.ffmpeg_path = ""
    state.get_db_path.side_effect = lambda config: str(
        tmp_path / f"{config['label']}.db"
    )
    for config in configs:
        (tmp_path / f"{config['label']}.db").touch()

    stats_by_path = {
        "Movies": FfprobeStats(10, 10, 20, 3, datetime(2026, 11, 8, 8, 30, tzinfo=UTC)),
        "TV": FfprobeStats(20, 20, 40, 6, datetime(2026, 11, 9, 9, 45, tzinfo=UTC)),
    }
    monkeypatch.setattr(
        "MyVideoExplorer.settings.media.settings_meta_stats_worker.FfprobeUtil",
        lambda _ffmpeg_path, _db_path: MagicMock(
            get_stats=lambda: stats_by_path.get(
                "Movies" if "Movies.db" in _db_path else "TV"
            )
        ),
    )
    tab = SettingsMetaTab(state, MagicMock(), MagicMock(), LangEn())
    qtbot.addWidget(tab)
    qtbot.waitUntil(lambda: len(_get_stats_values(tab)) == 5)
    return tab, stats_by_path


def _get_stats_values(tab) -> list[str]:
    """Extract text from the value labels in scan_stats_layout."""
    values = []
    for i in range(tab.scan_stats_layout.count()):
        item = tab.scan_stats_layout.itemAt(i)
        if item is None:
            continue
        layout = item.layout()
        if layout is not None:
            for j in range(layout.count()):
                sub_item = layout.itemAt(j)
                if sub_item is not None:
                    widget = sub_item.widget()
                    if widget is not None and widget.objectName().startswith(
                        "meta_stats_val_"
                    ):
                        values.append(widget.text())
    return values


def _first_stats_value(tab) -> str | None:
    values = _get_stats_values(tab)
    return values[0] if values else None


def _get_stats_tooltips(tab) -> list[str]:
    """Extract tooltips from the icon labels in scan_stats_layout."""
    tooltips = []
    for i in range(tab.scan_stats_layout.count()):
        item = tab.scan_stats_layout.itemAt(i)
        if item is None:
            continue
        layout = item.layout()
        if layout is not None:
            for j in range(layout.count()):
                sub_item = layout.itemAt(j)
                if sub_item is not None:
                    widget = sub_item.widget()
                    if widget is not None and widget.objectName().startswith(
                        "meta_stats_icon_"
                    ):
                        tooltips.append(widget.toolTip())
    return tooltips


def test_meta_stats_show_selected_config_and_aggregate_scan_all(meta_tab, qtbot):
    tab, _stats_by_path = meta_tab
    tab.apply_theme()
    stats_value_label = tab.findChild(QWidget, "meta_stats_val_0")
    assert stats_value_label is not None
    assert stats_value_label.font().pointSize() == APP_THEME.font_size - 4

    tab.scan_target_combo.setCurrentText("Movies")
    qtbot.waitUntil(lambda: _first_stats_value(tab) == "10")
    values = _get_stats_values(tab)
    tooltips = _get_stats_tooltips(tab)
    assert values[0] == "10"  # Probed files
    assert tooltips[0] == "Probed files"
    assert values[1] == "10"  # Video streams
    assert values[2] == "20"  # Audio streams
    assert values[3] == "3"  # Subtitle streams
    assert "2026-11-08 08:30am" in tooltips[4]

    tab.scan_target_combo.setCurrentText("Scan All")
    qtbot.waitUntil(lambda: _first_stats_value(tab) == "30")
    values = _get_stats_values(tab)
    tooltips = _get_stats_tooltips(tab)
    assert values[0] == "30"  # Probed files (10 + 20)
    assert values[1] == "30"  # Video streams (10 + 20)
    assert values[2] == "60"  # Audio streams (20 + 40)
    assert values[3] == "9"  # Subtitle streams (3 + 6)
    assert "2026-11-09 09:45am" in tooltips[4]


def test_meta_last_scanned_value_should_fit_full_timestamp(meta_tab, qtbot):
    tab, _stats_by_path = meta_tab
    tab.apply_theme()
    tab.scan_target_combo.setCurrentText("Movies")
    qtbot.waitUntil(
        lambda: (
            (label := tab.findChild(QLabel, "meta_stats_val_4")) is not None
            and label.text() == "11/08 08am"
        )
    )

    last_scanned_label = tab.findChild(QLabel, "meta_stats_val_4")
    assert last_scanned_label is not None
    assert last_scanned_label.width() >= last_scanned_label.sizeHint().width()


def test_ffmpeg_download_link_should_share_row_with_status_below_path_picker(meta_tab):
    tab, _stats_by_path = meta_tab

    path_picker_row = tab.content_layout.itemAt(1).layout()
    link_status_row = tab.content_layout.itemAt(2).layout()

    assert path_picker_row is not None
    assert path_picker_row.itemAt(0).widget() is tab.ffmpeg_path_edit
    assert link_status_row is not None
    assert link_status_row.itemAt(0).widget() is tab.ffmpeg_download_link
    assert link_status_row.itemAt(1).widget() is tab.ffmpeg_status_label
    assert tab.ffmpeg_status_label.isHidden()


def test_meta_stats_refresh_after_scan_finishes(meta_tab, qtbot):
    tab, stats_by_path = meta_tab
    tab.scan_target_combo.setCurrentText("Movies")
    stats_by_path["Movies"] = FfprobeStats(
        12, 12, 24, 4, datetime(2026, 11, 9, 10, 0, tzinfo=UTC)
    )
    tab._on_worker_stats_updated("Movies", stats_by_path["Movies"])

    stats_by_path["Movies"] = FfprobeStats(
        30, 30, 60, 10, datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    )
    values = _get_stats_values(tab)
    tooltips = _get_stats_tooltips(tab)
    assert values[0] == "12"  # Probed files
    assert values[1] == "12"  # Video streams
    assert values[2] == "24"  # Audio streams
    assert "2026-11-09 10:00am" in tooltips[4]

    tab._current_worker = MagicMock()
    tab._scan_configs = [{"label": "Movies"}]
    tab._scan_index = 0

    tab._on_worker_finished()
    qtbot.waitUntil(lambda: _first_stats_value(tab) == "12")

    values = _get_stats_values(tab)
    tooltips = _get_stats_tooltips(tab)
    assert values[0] == "12"  # Probed files
    assert values[1] == "12"  # Video streams
    assert values[2] == "24"  # Audio streams
    assert "2026-11-09 10:00am" in tooltips[4]


def test_scan_summary_is_wired_and_remains_visible_after_worker_finishes(
    meta_tab, monkeypatch
):
    tab, _stats_by_path = meta_tab
    worker = MagicMock()
    monkeypatch.setattr(
        "MyVideoExplorer.settings.media.settings_meta_tab.FfprobeWorker",
        lambda **_kwargs: worker,
    )
    tab._scan_configs = [{"label": "Movies"}]
    tab._scan_index = 0
    tab._scan_new_only = False
    tab._ffmpeg_folder = "ffmpeg"
    tab.stage_label.show()

    tab._start_next_scan()

    worker.scan_summary.connect.assert_called_once_with(tab._on_worker_scan_summary)
    worker.scan_summary.connect.call_args.args[0](2, 1, 3)
    worker.finished.connect.call_args.args[0]()

    assert tab.stage_label.text() == "Probe results: 2 succeeded, 1 skipped, 3 failed"
    assert not tab.stage_label.isHidden()


def test_meta_scan_should_validate_ffprobe_binary(tmp_path, meta_tab):
    tab, _stats_by_path = meta_tab
    binary_dir = tmp_path / "ffmpeg-bin"
    binary_dir.mkdir()
    (binary_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")).touch()
    tab.ffmpeg_path_edit.setText(str(binary_dir))

    assert tab._validate_ffmpeg_path() is False
    assert tab.scan_button.isEnabled() is False

    (binary_dir / ("ffprobe.exe" if os.name == "nt" else "ffprobe")).touch()

    assert tab._validate_ffmpeg_path() is True
    assert tab.scan_button.isEnabled() is True
    assert tab.ffmpeg_status_label.text() == "ffprobe found"


def test_meta_stats_worker_should_query_off_gui_thread(qtbot, monkeypatch):
    query_threads = []

    class _StatsReader:
        def __init__(self, _ffmpeg_folder: str, _db_path: str) -> None:
            pass

        def get_stats(self):
            query_threads.append(threading.get_ident())

    monkeypatch.setattr(
        "MyVideoExplorer.settings.media.settings_meta_stats_worker.FfprobeUtil",
        _StatsReader,
    )
    worker = SettingsMetaStatsWorker("ffmpeg", "media.db", 4, "Movies")
    results = []
    worker.completed.connect(
        lambda generation, label, stats: results.append((generation, label, stats))
    )
    gui_thread = threading.get_ident()

    with qtbot.waitSignal(worker.completed, timeout=5000):
        worker.start()
    worker.wait()

    assert results == [(4, "Movies", None)]
    assert query_threads and query_threads[0] != gui_thread


def test_meta_settings_footer_is_last_after_expanding_spacer(meta_tab):
    tab, _stats_by_path = meta_tab
    footer = tab.findChild(QWidget, "meta_settings_footer")

    assert footer is not None
    assert tab.content_layout.itemAt(tab.content_layout.count() - 1).widget() is footer
    assert tab.content_layout.itemAt(tab.content_layout.count() - 2).spacerItem()


@pytest.mark.parametrize(
    ("scan_option", "expected_scan_new_only"),
    [
        (SCAN_MEDIA_OPTION_NEW_ONLY, True),
        (SCAN_MEDIA_OPTION_RESCAN_ALL, False),
    ],
)
def test_meta_scan_option_should_emit_scan_new_only_value(
    meta_tab, monkeypatch, scan_option, expected_scan_new_only
):
    tab, _stats_by_path = meta_tab
    emitted_payloads = []
    tab.scan_requested.connect(emitted_payloads.append)
    monkeypatch.setattr(tab, "_is_ffmpeg_valid", lambda: True)
    monkeypatch.setattr(tab, "_start_next_scan", lambda: None)
    tab.ffmpeg_path_edit.setText("ffmpeg")
    tab.scan_target_combo.setCurrentText("Scan All")
    assert tab.scan_meta_option.currentData() == SCAN_MEDIA_OPTION_RESCAN_ALL
    tab.scan_meta_option.setCurrentIndex(tab.scan_meta_option.findData(scan_option))

    tab._on_scan_clicked()

    assert len(emitted_payloads) == 1
    assert emitted_payloads[0].data["target"] == "all"
    assert emitted_payloads[0].data["scan_new_only"] is expected_scan_new_only


def test_meta_stats_reset_when_scan_starts(meta_tab, monkeypatch, qtbot):
    tab, stats_by_path = meta_tab
    tab.scan_target_combo.setCurrentText("Movies")
    qtbot.waitUntil(lambda: _first_stats_value(tab) == "10")
    monkeypatch.setattr(tab, "_is_ffmpeg_valid", lambda: True)
    monkeypatch.setattr(tab, "_start_next_scan", lambda: None)
    tab.ffmpeg_path_edit.setText("ffmpeg")

    tab._on_scan_clicked()

    assert _get_stats_values(tab)[:4] == ["0", "0", "0", "0"]
