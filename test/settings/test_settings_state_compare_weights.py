from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.settings import settings_state as settings_state_module
from MyVideoExplorer.settings.settings_state import (
    DEFAULT_COMPARE_WEIGHTS,
    SettingsState,
)
from MyVideoExplorer.utils.serialization.json_util import JsonUtil


def _create_state(tmp_path):
    with (
        patch.object(SettingsState, "_load_settings"),
        patch.object(SettingsState, "_ensure_defaults"),
    ):
        return SettingsState(MagicMock(), filter_db_path=tmp_path / "filter_catalog.db")


def test_compare_weights_should_start_with_configured_defaults(tmp_path):
    state = _create_state(tmp_path)

    assert state.compare_weights == DEFAULT_COMPARE_WEIGHTS


@pytest.mark.parametrize(
    "media_settings",
    [
        {},
        {"compare_weights": [15, 15, 10, 5, 5, 5]},
        {
            "compare_weights": {
                "bitrate": 20,
                "audio_channels": -1,
                "resolution": "10",
                "codec": True,
            }
        },
    ],
)
def test_load_media_should_default_missing_or_invalid_compare_weights(
    tmp_path, monkeypatch, media_settings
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
        media_settings if path == settings_file else {}
    )

    state.load_media()

    expected = dict(DEFAULT_COMPARE_WEIGHTS)
    if isinstance(media_settings.get("compare_weights"), dict):
        expected["bitrate"] = media_settings["compare_weights"].get(
            "bitrate", DEFAULT_COMPARE_WEIGHTS["bitrate"]
        )
    assert state.compare_weights == expected


def test_compare_weights_should_persist_and_reload_from_media_settings(
    tmp_path, monkeypatch
):
    defaults_file = tmp_path / "defaults.json"
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(settings_state_module, "DEFAULTS_MEDIA_FILE", defaults_file)
    monkeypatch.setattr(settings_state_module, "SETTINGS_MEDIA_FILE", settings_file)

    state = _create_state(tmp_path)
    state.json_util = JsonUtil(MagicMock())
    state._ensure_defaults = MagicMock()
    state._normalize_media_config_paths = MagicMock()
    state.compare_weights = {
        "bitrate": 25,
        "audio_channels": 20,
        "resolution": 12,
        "codec": 8,
        "file_size": 7,
        "subtitles": 3,
    }

    state.save_media()

    reloaded = _create_state(tmp_path)
    reloaded.json_util = JsonUtil(MagicMock())
    reloaded.load_media()

    assert reloaded.compare_weights == state.compare_weights
