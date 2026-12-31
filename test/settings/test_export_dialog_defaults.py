from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QStandardPaths

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings import settings_tags
from MyVideoExplorer.settings.filters import settings_filter_tab
from MyVideoExplorer.settings.media import settings_media_tab
from MyVideoExplorer.utils.filesystem.file_util import FileUtils


@pytest.mark.parametrize(
    ("settings_module", "export_handler", "filename"),
    [
        (
            settings_media_tab,
            settings_media_tab.SettingsMediaTab._on_export_clicked,
            "media_export.json",
        ),
        (
            settings_filter_tab,
            settings_filter_tab.SettingsFilterTab._on_export_clicked,
            "filters_export.json",
        ),
        (
            settings_tags,
            settings_tags.SettingsTagsTab._on_export_clicked,
            "tags_export.json",
        ),
    ],
)
def test_export_dialog_should_start_in_downloads_with_existing_filename_and_filter(
    settings_module: Any,
    export_handler: Any,
    filename: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    download_location = MagicMock(return_value=str(downloads))
    monkeypatch.setattr(QStandardPaths, "writableLocation", download_location)

    get_save_file_name = MagicMock(return_value=("", ""))
    monkeypatch.setattr(
        settings_module.QFileDialog, "getSaveFileName", get_save_file_name
    )

    tab: Any = SimpleNamespace(lang=LangEn())
    if settings_module is settings_media_tab:
        tab._warn_media_operation_in_progress = MagicMock(return_value=False)

    export_handler(tab)

    download_location.assert_called_once_with(
        QStandardPaths.StandardLocation.DownloadLocation
    )
    assert get_save_file_name.call_args.args[2] == FileUtils.normalize_path(
        downloads / filename
    )
    assert get_save_file_name.call_args.args[3] == "JSON Files (*.json)"
