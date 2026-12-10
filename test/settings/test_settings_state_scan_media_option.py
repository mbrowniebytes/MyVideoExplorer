from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.settings import settings_state as settings_state_module
from MyVideoExplorer.settings.settings_state import (
    DEFAULT_SCAN_MEDIA_OPTION,
    SCAN_MEDIA_OPTION_NEW_ONLY,
    SettingsState,
)


def _create_state(tmp_path):
    with (
        patch.object(SettingsState, "_load_settings"),
        patch.object(SettingsState, "_ensure_defaults"),
    ):
        return SettingsState(MagicMock(), filter_db_path=tmp_path / "filter_catalog.db")


@pytest.mark.parametrize(
    ("settings_data", "expected"),
    [
        ({}, DEFAULT_SCAN_MEDIA_OPTION),
        ({"scan_media_option": "unsupported"}, DEFAULT_SCAN_MEDIA_OPTION),
        (
            {"scan_media_option": SCAN_MEDIA_OPTION_NEW_ONLY},
            SCAN_MEDIA_OPTION_NEW_ONLY,
        ),
    ],
)
def test_load_media_should_validate_scan_option_with_legacy_default(
    tmp_path, monkeypatch, settings_data, expected
):
    defaults_file = tmp_path / "defaults.json"
    settings_file = tmp_path / "settings.json"
    defaults_file.touch()
    settings_file.touch()
    monkeypatch.setattr(settings_state_module, "DEFAULTS_MEDIA_FILE", defaults_file)
    monkeypatch.setattr(settings_state_module, "SETTINGS_MEDIA_FILE", settings_file)
    state = _create_state(tmp_path)
    state.json_util = MagicMock()
    state.json_util.load_json.side_effect = lambda path: (
        settings_data if path == settings_file else {}
    )

    state.load_media()

    assert state.scan_media_option == expected


def test_save_media_should_persist_scan_option(tmp_path):
    state = _create_state(tmp_path)
    state.media_configs = []
    state._db_enabled = True
    state.ffmpeg_path = ""
    state.scan_media_option = SCAN_MEDIA_OPTION_NEW_ONLY
    state.json_util = MagicMock()
    state._ensure_defaults = MagicMock()
    state._normalize_media_config_paths = MagicMock()

    state.save_media()

    saved_settings = state.json_util.save_json.call_args.args[1]
    assert saved_settings["scan_media_option"] == SCAN_MEDIA_OPTION_NEW_ONLY
