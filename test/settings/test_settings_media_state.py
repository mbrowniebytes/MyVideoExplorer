from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.settings.media.settings_media_state import load_media_settings
from MyVideoExplorer.utils.serialization.json_util import JsonUtil


@pytest.mark.parametrize("malformed", [None, "not-a-list", 7, {"label": "Bad"}])
def test_load_media_settings_should_fall_back_for_malformed_collection(
    malformed, tmp_path, caplog
):
    current_configs = [{"label": "Current", "path": "/current"}]
    json_util = MagicMock(spec=JsonUtil)
    json_util.load_json.return_value = {"media_configs": malformed}

    with caplog.at_level(
        logging.WARNING,
        logger="MyVideoExplorer.settings.media.settings_media_state",
    ):
        result = load_media_settings(
            json_util,
            current_configs=current_configs,
            current_db_enabled=True,
            settings_file=tmp_path / "settings_media.json",
            defaults_file=tmp_path / "defaults_media.json",
        )

    assert result["media_configs"] == current_configs
    assert "expected a list" in caplog.text


def test_load_media_settings_should_keep_valid_dicts_and_skip_mixed_entries(
    tmp_path, caplog
):
    valid_config = {"label": "Valid", "path": str(tmp_path / "media")}
    json_util = MagicMock(spec=JsonUtil)
    json_util.load_json.return_value = {
        "media_configs": [valid_config, "invalid", None, 7]
    }

    with caplog.at_level(
        logging.WARNING,
        logger="MyVideoExplorer.settings.media.settings_media_state",
    ):
        result = load_media_settings(
            json_util,
            current_configs=[],
            current_db_enabled=True,
            settings_file=tmp_path / "settings_media.json",
            defaults_file=tmp_path / "defaults_media.json",
        )

    assert result["media_configs"] == [
        {"label": "Valid", "path": (tmp_path / "media").as_posix()}
    ]
    assert "Skipped 3 invalid media_configs entries" in caplog.text
