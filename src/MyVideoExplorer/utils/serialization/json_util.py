from __future__ import annotations

import datetime as dt
import os
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

import msgspec

from MyVideoExplorer.utils.logging.log_util import LogUtil


class JsonUtil:
    """Utility class for JSON file operations with backup management."""

    DEFAULT_ENCODING = "utf-8"
    DEFAULT_INDENT = 4
    MAX_BACKUPS_DEFAULT = 5
    CFG_DIR = Path("cfg")

    def __init__(self, log_util: LogUtil) -> None:
        self.log_util = log_util
        self._replace_locks: dict[Path, threading.Lock] = {}
        self._replace_locks_guard = threading.Lock()

    def _replace_lock(self, file_path: Path) -> threading.Lock:
        key = file_path.resolve(strict=False)
        with self._replace_locks_guard:
            return self._replace_locks.setdefault(key, threading.Lock())

    def ensure_defaults(
        self, cfg_dir: Path, defaults_file: Path, default_data: dict[str, Any]
    ) -> None:
        """Create config directory and default JSON file if they don't exist."""
        cfg_dir.mkdir(parents=True, exist_ok=True)

        if not defaults_file.exists():
            self.save_json(defaults_file, default_data)

    def load_json(self, file_path: Path) -> dict[str, Any]:
        """Load JSON data from a file. Returns empty dict on error or missing file."""
        data = self.load_json_value(file_path)
        if isinstance(data, dict):
            return data
        self.log_util.error(f"Failed to load {file_path}: expected a JSON object")
        return {}

    def load_json_value(self, file_path: Path) -> Any:
        """Load any valid JSON root value, including packaged array documents."""
        if not file_path.exists():
            return {}
        try:
            return msgspec.json.decode(file_path.read_bytes())
        except (OSError, msgspec.DecodeError) as e:
            self.log_util.error(f"Failed to load {file_path}: {e}")
            return {}

    def save_json(self, file_path: Path, data: dict[str, Any]) -> None:
        """Atomically write JSON or raise when persistence fails."""
        temp_path: Path | None = None
        try:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            raw = msgspec.json.encode(data)
            formatted = msgspec.json.format(raw, indent=self.DEFAULT_INDENT)
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{file_path.name}.",
                suffix=".tmp",
                dir=file_path.parent,
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                temp_file.write(formatted)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            with self._replace_lock(file_path):
                temp_path.replace(file_path)
        except OSError as e:
            self.log_util.error(f"Failed to save {file_path}: {e}")
            raise
        finally:
            if temp_path is not None and temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass

    def backup_file(
        self, file_path: Path, max_backups: int = MAX_BACKUPS_DEFAULT
    ) -> None:
        """Manage daily backups of a file, keeping up to max_backups."""
        if not file_path.exists():
            return

        backup_dir = file_path.parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)

        backup_pattern = f"{file_path.stem}_*{file_path.suffix}"

        try:
            current_contents = file_path.read_text(encoding=self.DEFAULT_ENCODING)
        except OSError as e:
            self.log_util.error(f"Failed to read {file_path}: {e}")
            return

        # Only backup if the content has changed since the latest backup.
        backups = sorted(
            backup_dir.glob(backup_pattern),
            reverse=True,
            key=lambda p: p.stat().st_mtime,
        )
        if backups:
            latest_backup = backups[0]
            try:
                if (
                    latest_backup.read_text(encoding=self.DEFAULT_ENCODING)
                    == current_contents
                ):
                    return
            except OSError:
                pass

        today_str = dt.datetime.now(dt.UTC).astimezone().strftime("%Y-%m-%d")
        backup_name = backup_dir / f"{file_path.stem}_{today_str}{file_path.suffix}"

        suffix_index = 2
        while backup_name.exists():
            backup_name = backup_dir / (
                f"{file_path.stem}_{today_str}_{suffix_index}{file_path.suffix}"
            )
            suffix_index += 1

        try:
            shutil.copy2(file_path, backup_name)
        except OSError as e:
            self.log_util.error(f"Failed to backup {file_path}: {e}")
            return

        # Keep only the max_backups most recent backups
        backups = sorted(
            backup_dir.glob(backup_pattern),
            reverse=True,
            key=lambda p: p.stat().st_mtime,
        )

        for old_backup in backups[max_backups:]:
            try:
                old_backup.unlink()
            except OSError as e:
                self.log_util.warning(f"Failed to delete old backup {old_backup}: {e}")
