from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.settings.settings_state_helpers import (
    VIDEO_PLAYER_DEFAULTS,
    normalize_video_player_configs,
)


def _make_state(tmp_path: Path) -> SettingsState:
    with (
        patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"),
        patch("MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"),
    ):
        return SettingsState(MagicMock(), filter_db_path=tmp_path / "filter_catalog.db")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    import json

    path.write_text(json.dumps(payload), encoding="utf-8")


def test_normalize_should_fill_defaults_for_missing_entries():
    configs = normalize_video_player_configs(None)

    assert [config["id"] for config in configs] == [
        player_id for player_id, _, _ in VIDEO_PLAYER_DEFAULTS
    ]
    assert configs[0]["is_default"] is True


def test_normalize_should_keep_saved_executable_and_arguments():
    configs = normalize_video_player_configs(
        [
            {
                "id": "vlc",
                "executable": "D:/Apps/vlc.exe",
                "arguments": "--fullscreen",
            }
        ]
    )

    vlc = next(config for config in configs if config["id"] == "vlc")
    assert vlc["executable"] == "D:/Apps/vlc.exe"
    assert vlc["arguments"] == "--fullscreen"
    # Unknown ids in stored data are dropped; known ids keep defaults elsewhere.
    assert len(configs) == len(VIDEO_PLAYER_DEFAULTS)


def test_normalize_should_prefer_explicit_default_flag_over_saved_flag():
    configs = normalize_video_player_configs(
        [
            {"id": "os_default", "is_default": False},
            {"id": "mpc_qt", "is_default": True},
        ]
    )

    assert next(c for c in configs if c["id"] == "mpc_qt")["is_default"] is True
    assert next(c for c in configs if c["id"] == "os_default")["is_default"] is False


def test_normalize_should_fall_back_to_os_default_when_no_default_set():
    configs = normalize_video_player_configs([{"id": "vlc", "is_default": False}])

    assert next(c for c in configs if c["id"] == "os_default")["is_default"] is True
    assert sum(c["is_default"] for c in configs) == 1


def test_normalize_should_ignore_non_string_ids_and_non_dict_entries():
    configs = normalize_video_player_configs(
        ["junk", {"id": 42, "is_default": True}, {"id": "vlc"}]
    )

    assert next(c for c in configs if c["id"] == "vlc")["is_default"] is False
    assert sum(c["is_default"] for c in configs) == 1


def test_show_icon_always_true_for_os_default_and_saved_elsewhere():
    configs = normalize_video_player_configs(
        [
            {"id": "os_default", "show_icon": False},
            {"id": "vlc", "show_icon": True},
        ]
    )

    assert next(c for c in configs if c["id"] == "os_default")["show_icon"] is True
    assert next(c for c in configs if c["id"] == "vlc")["show_icon"] is True
    # mpv-style custom stays off unless saved
    assert next(c for c in configs if c["id"] == "mpc_qt")["show_icon"] is False


def test_load_player_settings_should_migrate_legacy_configs_when_player_file_absent(
    tmp_path: Path,
) -> None:
    state = _make_state(tmp_path)
    legacy = [{"id": "vlc", "executable": "D:/legacy/vlc.exe", "is_default": True}]

    fake_player_file = tmp_path / "settings_player.json"
    assert not fake_player_file.exists()

    with (
        patch(
            "MyVideoExplorer.settings.settings_state.DEFAULTS_PLAYER_FILE",
            fake_player_file,
        ),
        patch(
            "MyVideoExplorer.settings.settings_state.SETTINGS_PLAYER_FILE",
            fake_player_file,
        ),
    ):
        state._load_player_settings({"video_player_configs": legacy})

    vlc = next(c for c in state.video_player_configs if c["id"] == "vlc")
    assert vlc["executable"] == "D:/legacy/vlc.exe"
    assert vlc["is_default"] is True


def test_load_player_settings_should_ignore_legacy_when_player_file_exists(
    tmp_path: Path,
) -> None:
    state = _make_state(tmp_path)
    player_file = tmp_path / "settings_player.json"
    _write_json(player_file, {"video_player_configs": []})

    with (
        patch(
            "MyVideoExplorer.settings.settings_state.DEFAULTS_PLAYER_FILE",
            tmp_path / "defaults_player.json",
        ),
        patch(
            "MyVideoExplorer.settings.settings_state.SETTINGS_PLAYER_FILE",
            player_file,
        ),
    ):
        import json as _json

        (tmp_path / "defaults_player.json").write_text(
            _json.dumps({"video_player_configs": []}), encoding="utf-8"
        )
        state._load_player_settings({"video_player_configs": [{"id": "vlc"}]})

    # With a real player settings file present, legacy app data is not merged in;
    # normalization yields pure defaults.
    assert len(state.video_player_configs) == len(VIDEO_PLAYER_DEFAULTS)
    assert (
        next(c for c in state.video_player_configs if c["id"] == "vlc")["is_default"]
        is False
    )


def test_json_round_trip_of_normalized_configs_keeps_defaults():
    import json

    configs = normalize_video_player_configs(None)
    restored = normalize_video_player_configs(json.loads(json.dumps(configs)))

    assert restored == configs
