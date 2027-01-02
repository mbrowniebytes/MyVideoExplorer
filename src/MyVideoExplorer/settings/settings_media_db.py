from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.text.name_validation import validate_name


def sanitize_media_label(label: Any) -> str:
    """Sanitize a media folder label for use in database file names.

    Replaces characters that are invalid for file names (slashes, wildcards,
    etc.) and collapses whitespace. It does not enforce the shared name
    validation pattern — use validate_name() for that. The result is safe for
    constructing DB file paths.
    """
    text = str(label).strip() if label is not None else ""
    if not text:
        return ""
    text = re.sub(r"[\\/:*?\"<>|]", "_", text)
    text = re.sub(r"[^a-zA-Z0-9_.\-\s]", "_", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.strip(" ._-")
    return text


def validate_media_label(label: str) -> tuple[bool, str]:
    """Validate a media folder label using the shared name validation."""
    return validate_name(label)


def get_db_path(
    folder_config: dict[str, Any], label_override: str | None = None
) -> str:
    """Return the media-database file path for a media configuration."""
    label = sanitize_media_label(
        label_override
        if label_override is not None
        else folder_config.get("label", "media")
    )
    if not label or label in {".", ".."}:
        label = "media"
    # Store DB path using POSIX separator to keep file naming consistent across platforms
    return f"db/media_{label}.db"


def get_media_db_filename(label: Any) -> str:
    """Build the media-database filename for a media label.

    DB-layer naming rule: `db/media_<safe-label>.db`, using a POSIX separator so
    database file names stay consistent across platforms. Workers and UI code
    must call this instead of re-implementing the sanitization inline.
    """
    safe_label = sanitize_media_label(label)
    if safe_label in {"", ".", ".."}:
        safe_label = "media"
    return f"db/media_{safe_label}.db"


def rename_db_for_media_config(media_config: dict[str, Any]) -> None:
    """Rename the media database file after a label change on one config."""
    previous_label = str(media_config.get("_previous_label", "")).strip()
    current_label = str(media_config.get("label", "")).strip()
    if not previous_label or previous_label == current_label:
        return

    old_db = Path(get_db_path({"label": previous_label}, previous_label))
    new_db = Path(get_db_path({"label": current_label}, current_label))
    rename_media_database_file(old_db, new_db)
    media_config["_previous_label"] = current_label


def sync_db_file_names(media_configs: list[dict[str, Any]]) -> None:
    """Rename databases for every config whose label changed, with rollback."""
    plans: list[tuple[dict[str, Any], str, Path, Path]] = []
    destinations: set[str] = set()
    for config in media_configs:
        if not isinstance(config, dict):
            continue
        previous_label = str(config.get("_previous_label", "")).strip()
        current_label = str(config.get("label", "")).strip()
        if not previous_label or previous_label == current_label:
            continue

        old_db = Path(get_db_path({"label": previous_label}, previous_label))
        new_db = Path(get_db_path({"label": current_label}, current_label))
        if not same_media_database_path(old_db, new_db):
            destination = str(new_db.resolve()).casefold()
            if destination in destinations:
                raise ValueError(
                    f"More than one media configuration targets '{new_db.name}'."
                )
            destinations.add(destination)
            if new_db.exists():
                raise ValueError(
                    f"The database file '{new_db.name}' already exists. "
                    "Please choose a unique media name."
                )
        plans.append((config, current_label, old_db, new_db))

    renamed: list[tuple[Path, Path]] = []
    try:
        for _config, _label, old_db, new_db in plans:
            if rename_media_database_file(old_db, new_db):
                renamed.append((old_db, new_db))
    except (OSError, ValueError) as error:
        rollback_errors: list[str] = []
        for old_db, new_db in reversed(renamed):
            try:
                if old_db.exists():
                    raise OSError(f"Cannot restore occupied path '{old_db}'.")
                new_db.replace(old_db)
            except OSError as rollback_error:
                rollback_errors.append(str(rollback_error))
        if rollback_errors:
            raise OSError(
                f"Media database rename failed: {error}. Rollback failed: "
                + "; ".join(rollback_errors)
            ) from error
        raise

    for config, current_label, _old_db, _new_db in plans:
        config["_previous_label"] = current_label


def same_media_database_path(first: Path, second: Path) -> bool:
    """Compare database paths using the host platform's path identity rules."""
    return FileUtils.path_identity(first) == FileUtils.path_identity(second)


def rename_media_database_file(old_db: Path, new_db: Path) -> bool:
    """Rename one media database without replacing an existing destination."""
    if same_media_database_path(old_db, new_db):
        return False
    if new_db.exists():
        raise ValueError(
            f"The database file '{new_db.name}' already exists. "
            "Please choose a unique media name."
        )
    if not old_db.exists():
        return False

    try:
        old_db.replace(new_db)
    except OSError as error:
        raise OSError(
            f"Unable to rename database file from '{old_db.name}' to '{new_db.name}'. "
            f"Original media name kept. Details: {error}"
        ) from error
    return True
