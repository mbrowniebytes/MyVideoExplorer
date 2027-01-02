"""Media-tab settings slice: load/validate/save of media settings JSON.

Extracted from `settings_state.py` so the orchestrator keeps only delegation.
Owns the media settings constants/validators; `settings_state` re-exports them
for backward compatibility.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from MyVideoExplorer.settings.settings_media_db import (
    sanitize_media_label,
    validate_media_label,
)
from MyVideoExplorer.utils.filesystem.file_util import FileUtils, validate_path
from MyVideoExplorer.utils.serialization.json_util import JsonUtil

SETTINGS_MEDIA_FILE = Path("cfg") / "settings_media.json"
DEFAULTS_MEDIA_FILE = (
    Path(__file__).resolve().parent.parent / "cfg" / "defaults_media.json"
)

SCAN_MEDIA_TIMEOUT_OPTIONS = (30, 60, 120, 300, 600)
DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS = 120
SCAN_MEDIA_OPTION_NEW_ONLY = "new_only"
SCAN_MEDIA_OPTION_RESCAN_ALL = "rescan_all"
SCAN_MEDIA_OPTION_VALUES = (SCAN_MEDIA_OPTION_NEW_ONLY, SCAN_MEDIA_OPTION_RESCAN_ALL)
DEFAULT_SCAN_MEDIA_OPTION = SCAN_MEDIA_OPTION_RESCAN_ALL
SCAN_META_OPTION_NEW_ONLY = SCAN_MEDIA_OPTION_NEW_ONLY
SCAN_META_OPTION_RESCAN_ALL = SCAN_MEDIA_OPTION_RESCAN_ALL
SCAN_META_OPTION_VALUES = (SCAN_META_OPTION_NEW_ONLY, SCAN_META_OPTION_RESCAN_ALL)
DEFAULT_SCAN_META_OPTION = SCAN_META_OPTION_RESCAN_ALL

_ICON_DEFAULT = "fa6s.folder"
logger = logging.getLogger(__name__)


def validated_scan_media_timeout(value: Any) -> int:
    try:
        timeout = int(value)
    except TypeError, ValueError:
        return DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS
    return (
        timeout
        if timeout in SCAN_MEDIA_TIMEOUT_OPTIONS
        else DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS
    )


def validated_scan_media_option(value: Any) -> str:
    return value if value in SCAN_MEDIA_OPTION_VALUES else DEFAULT_SCAN_MEDIA_OPTION


def validated_scan_meta_option(value: Any) -> str:
    return value if value in SCAN_META_OPTION_VALUES else DEFAULT_SCAN_META_OPTION


def load_media_settings(
    json_util: JsonUtil,
    *,
    current_configs: list[dict[str, Any]],
    current_db_enabled: bool,
    settings_file: Path = SETTINGS_MEDIA_FILE,
    defaults_file: Path = DEFAULTS_MEDIA_FILE,
) -> dict[str, Any]:
    """Load media settings from file, falling back to packaged defaults."""
    media_data = json_util.load_json(defaults_file)
    if settings_file.exists():
        media_data.update(json_util.load_json(settings_file))
    media_configs = normalize_media_config_paths(
        media_data.get("media_configs", current_configs),
        fallback_configs=current_configs,
    )
    return {
        "media_configs": media_configs,
        "db_enabled": bool(media_data.get("db_enabled", current_db_enabled)),
        "ffmpeg_path": media_data.get("ffmpeg_path", ""),
        "scan_media_option": validated_scan_media_option(
            media_data.get("scan_media_option", DEFAULT_SCAN_MEDIA_OPTION)
        ),
        "scan_meta_option": validated_scan_meta_option(
            media_data.get("scan_meta_option", DEFAULT_SCAN_META_OPTION)
        ),
        "compare_weights": media_data.get("compare_weights", {}),
    }


def ensure_media_icons(media_configs: list[dict[str, Any]]) -> None:
    """Ensure each folder config has an icon."""
    for config in media_configs:
        if isinstance(config, dict) and "icon" not in config:
            config["icon"] = _ICON_DEFAULT


def normalize_media_config_paths(
    media_configs: Any,
    *,
    fallback_configs: Any = None,
) -> list[dict[str, Any]]:
    """Normalize valid media config dictionaries and recover malformed shapes."""
    if not isinstance(media_configs, list):
        logger.warning(
            "Invalid media_configs setting: expected a list, got %s; "
            "falling back to current configs",
            type(media_configs).__name__,
        )
        media_configs = fallback_configs
    if not isinstance(media_configs, list):
        media_configs = []

    normalized_configs: list[dict[str, Any]] = []
    skipped_entries = 0
    for config in media_configs:
        if not isinstance(config, dict):
            skipped_entries += 1
            continue
        normalized_config = dict(config)
        if normalized_config.get("path"):
            normalized_config["path"] = FileUtils.normalize_path(
                str(normalized_config["path"])
            )
        normalized_configs.append(normalized_config)
    if skipped_entries:
        logger.warning(
            "Skipped %s invalid media_configs entr%s",
            skipped_entries,
            "y" if skipped_entries == 1 else "ies",
        )
    return normalized_configs


def media_settings_payload(state: Any) -> dict[str, Any]:
    """Build the media JSON payload from live state values (validating options)."""
    return {
        "media_configs": state.media_configs,
        "db_enabled": state._db_enabled,
        "ffmpeg_path": state.ffmpeg_path,
        "scan_media_option": validated_scan_media_option(state.scan_media_option),
        "scan_meta_option": validated_scan_meta_option(state.scan_meta_option),
        "compare_weights": dict(getattr(state, "compare_weights", {})),
    }


def validate_media_configs_slice(media_configs: list[dict[str, Any]]) -> list[str]:
    """Validate media folder configs; returns human-readable errors."""
    errors: list[str] = []
    seen_names: set[str] = set()
    seen_paths: set[str] = set()

    for idx, config in enumerate(media_configs, start=1):
        label = str(config.get("label", "")).strip()
        path_value = config.get("path", "")
        path = str(path_value) if path_value is not None else ""
        safe_label = sanitize_media_label(label)

        # Validate label characters using shared validation
        if label:
            is_valid, error_msg = validate_media_label(label)
            if not is_valid:
                errors.append(
                    f"Media config '{label}' has an invalid name. {error_msg}"
                )

        if not label:
            errors.append(f"Media config #{idx} is missing a name.")
        elif not safe_label:
            errors.append(f"Media config #{idx} has an invalid name: '{label}'")

        if not path:
            errors.append(
                f"Media config '{label or f'#{idx}'}' is missing a folder path."
            )
        else:
            # Validate path characters
            is_valid_path, path_error = validate_path(path)
            if not is_valid_path:
                errors.append(
                    f"Media config '{label or f'#{idx}'}' has an invalid path. {path_error}"
                )
            elif not Path(path).is_dir():
                errors.append(
                    f"Media config '{label or f'#{idx}'}' path does not exist: {path}"
                )

        # Check for duplicate paths (normalized and case-insensitive on Windows)
        if path:
            normalized_path = FileUtils.path_identity(FileUtils.normalize_path(path))
            if normalized_path in seen_paths:
                errors.append(
                    f"Media folder path '{path}' is already registered. "
                    "Each path must be unique."
                )
            seen_paths.add(normalized_path)

        if safe_label:
            normalized_name = safe_label.casefold()
            if normalized_name in seen_names:
                errors.append(
                    f"Media names must be unique. '{safe_label}' is used more than once."
                )
            seen_names.add(normalized_name)

    return errors
