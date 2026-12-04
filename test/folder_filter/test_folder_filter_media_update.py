from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


@pytest.fixture
def filter_db_path(tmp_path):
    """Provide an isolated filter database path to avoid file lock conflicts."""
    return tmp_path / "filter_catalog.db"


def test_media_combo_refresh_on_settings_signal(qtbot, filter_db_path: Path):
    """Verify the widget refreshes selected media paths after settings change."""
    mock_log_util = MagicMock()
    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            state = SettingsState(mock_log_util, filter_db_path=filter_db_path)
            state._db_enabled = False
            state.media_configs = [{"label": "Media1", "path": "/path1"}]
            state.selected_media_folders = ["/path1"]

            settings = MagicMock()
            settings.settings_data_model = state
            file_util = MagicMock(spec=FileUtil)
            engine = FolderFilterEngine(
                MagicMock(spec=NfoParseUtil), state, mock_log_util
            )
            widget = FolderFilters(
                engine, file_util, settings, mock_log_util, LangEn()
            ).build()
            qtbot.addWidget(widget)
            requests = []
            media_updates = []
            widget.filters_requested.connect(lambda: requests.append(True))
            state.media_folder_selection_changed.connect(media_updates.append)

            widget.media_filter_combo.set_selected_items(["Media1"], emit_signal=True)
            requests.clear()
            media_updates.clear()

            state.media_configs[0]["label"] = "NewMedia"
            state.settings_changed.emit(None)

            assert widget.media_filter_combo.selected_items() == ["NewMedia"]
            assert widget.media_filter_combo.widget.itemText(0) == "NewMedia"
            assert state.selected_media_folders == ["/path1"]
            assert widget.collect_media_filters() == [
                {"filter": "media", "value": ["/path1"]}
            ]
            assert requests == [True]
            assert media_updates == [["/path1"]]
