"""Pure helpers extracted from SettingsState: tags and video-player configs.

No Qt objects here besides dataclass-free plain functions so the logic stays
unit-testable without instantiating the QObject state class.
"""

from __future__ import annotations

import re
from typing import Any

from MyVideoExplorer.utils.text.name_validation import VALID_NAME_PATTERN

VIDEO_PLAYER_DEFAULTS: tuple[tuple[str, str, bool], ...] = (
    # (player_id, label, is_default)
    ("os_default", "OS default", True),
    ("vlc", "VLC", False),
    ("mpc_qt", "MPC-QT", False),
    ("custom", "Custom", False),
)


def is_valid_tag_name(tag: str) -> bool:
    """Check if a tag name matches the shared name validation pattern."""
    return bool(VALID_NAME_PATTERN.fullmatch(tag.strip()))


def normalize_tags(tags: Any) -> list[dict[str, str]]:
    if not isinstance(tags, list):
        return []
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in tags:
        if not isinstance(item, dict):
            continue
        tag = str(item.get("tag", "")).strip()
        if not tag or not is_valid_tag_name(tag) or tag.casefold() in seen:
            continue
        seen.add(tag.casefold())
        color = str(item.get("color", "#808080")).strip()
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            color = "#808080"
        normalized.append({"tag": tag, "color": color})
    return normalized


def default_video_player_configs() -> list[dict[str, Any]]:
    return [
        {
            "id": player_id,
            "label": label,
            "executable": {
                "vlc": "C:/Program Files/VideoLAN/VLC/vlc.exe",
                "mpc_qt": "C:/Program Files/MPC-QT/mpc-qt.exe",
            }.get(player_id, ""),
            "arguments": "",
            "is_default": is_default,
            "show_icon": is_default,
        }
        for player_id, label, is_default in VIDEO_PLAYER_DEFAULTS
    ]


def normalize_video_player_configs(value: Any) -> list[dict[str, Any]]:
    stored = (
        {
            entry.get("id"): entry
            for entry in value
            if isinstance(entry, dict) and isinstance(entry.get("id"), str)
        }
        if isinstance(value, list)
        else {}
    )
    selected_id = next(
        (
            entry["id"]
            for entry in (value if isinstance(value, list) else [])
            if isinstance(entry, dict)
            and isinstance(entry.get("id"), str)
            and entry.get("is_default") is True
        ),
        None,
    )
    configs = default_video_player_configs()
    for config in configs:
        saved = stored.get(config["id"], {})
        executable = saved.get("executable", config["executable"])
        if isinstance(executable, str):
            config["executable"] = executable
        arguments = saved.get("arguments", config["arguments"])
        if isinstance(arguments, str):
            config["arguments"] = arguments
        config["show_icon"] = (
            True
            if config["id"] == "os_default"
            else bool(saved.get("show_icon", config["show_icon"]))
        )
        config["is_default"] = (
            config["id"] == selected_id
            if selected_id is not None
            else bool(saved.get("is_default", config["is_default"]))
        )
    if not any(config["is_default"] for config in configs):
        configs[0]["is_default"] = True
    return configs
