from __future__ import annotations

from pathlib import Path
from unittest.mock import ANY, MagicMock, patch

from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


def test_db_toggle_refreshes_filters(qtbot, tmp_path: Path, monkeypatch):
    log_util = MagicMock()
    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            settings_state = SettingsState(
                log_util, filter_db_path=tmp_path / "filter_catalog.db"
            )
    settings_state._db_enabled = False
    settings_state.media_configs = [{"path": "/media", "label": "Media"}]
    settings_state.selected_media_folders = ["/media"]

    settings_mock = MagicMock()
    settings_mock.settings_data_model = settings_state

    file_util = MagicMock(spec=FileUtil)
    pending_scans = []

    def capture_scan(path, depth=0, on_complete=None, **_callbacks):
        pending_scans.append((path, on_complete))

    file_util.get_files_from_path_async.side_effect = capture_scan
    engine = FolderFilterEngine(MagicMock(spec=NfoParseUtil), settings_state, log_util)

    db_path = tmp_path / "media.duckdb"
    monkeypatch.setattr(
        settings_state,
        "get_db_path",
        lambda _config, label_override=None: db_path.as_posix(),
    )

    widget = FolderFilters(engine, file_util, settings_mock, log_util, LangEn()).build()
    qtbot.addWidget(widget)
    settings_state.saved_filters = [
        {"name": "Example", "filters": [{"filter": "Folder", "value": "film"}]}
    ]
    widget._refresh_saved_filters_combo()
    widget.saved_filters_combo.setCurrentIndex(
        widget.saved_filters_combo.findData("Example")
    )

    database_folder = FileUtilModel("dir", "Film", "/media/Film")
    widget.db_filter.filter = MagicMock(return_value=[database_folder])
    completed_results = []
    request_modes = []

    def apply_requested_filter():
        request_modes.append(settings_state.db_enabled())
        widget.apply_filters(on_complete=completed_results.append)

    widget.filters_requested.connect(apply_requested_filter)

    db_path.touch()
    settings_state._db_enabled = True
    settings_state.settings_changed.emit(None)

    qtbot.waitUntil(lambda: bool(completed_results))
    assert widget.db_filter.filter.call_args.kwargs == {
        "filters": [
            {"filter": "Folder", "value": "film"},
            {"filter": "media", "value": ["/media"]},
        ],
        "selected_folders": ["/media"],
        "cancellation": ANY,
    }
    assert completed_results == [[database_folder]]

    settings_state._db_enabled = False
    settings_state.settings_changed.emit(None)
    assert pending_scans[0][0] == "/media"
    filesystem_folders = [
        FileUtilModel("dir", "Film", "/media/Film"),
        FileUtilModel("dir", "Other", "/media/Other"),
    ]
    pending_scans[0][1](filesystem_folders)

    assert request_modes == [True, False]
    assert completed_results[-1] == [filesystem_folders[0]]
