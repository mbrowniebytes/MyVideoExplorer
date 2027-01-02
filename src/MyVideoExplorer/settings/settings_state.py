from __future__ import annotations

import shutil
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.compare.quality_comparison import DEFAULT_QUALITY_WEIGHTS
from MyVideoExplorer.db.filters.db_filters import (
    DEFAULT_FILTER_DB_PATH,
    GROUP_ID_UNSET,
    DbFilters,
    _UnsetValue,
)
from MyVideoExplorer.db.filters.saved_filter import SavedFilterRecord
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.settings import settings_state_helpers
from MyVideoExplorer.settings.filters.filter_import_result import FilterImportResult
from MyVideoExplorer.settings.filters.settings_filter_import import (
    load_playlists_from_json,
    migrate_legacy_filters,
)
from MyVideoExplorer.settings.media.settings_media_state import (  # noqa: F401 - re-export
    DEFAULT_SCAN_MEDIA_OPTION,
    DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS,
    DEFAULT_SCAN_META_OPTION,
    DEFAULTS_MEDIA_FILE,
    SCAN_MEDIA_OPTION_NEW_ONLY,
    SCAN_MEDIA_OPTION_RESCAN_ALL,
    SCAN_MEDIA_TIMEOUT_OPTIONS,
    SCAN_META_OPTION_NEW_ONLY,
    SCAN_META_OPTION_RESCAN_ALL,
    SETTINGS_MEDIA_FILE,
    ensure_media_icons,
    load_media_settings,
    media_settings_payload,
    normalize_media_config_paths,
    validate_media_configs_slice,
    validated_scan_media_option,
    validated_scan_media_timeout,
    validated_scan_meta_option,
)
from MyVideoExplorer.settings.settings_media_db import (
    get_db_path,
    rename_db_for_media_config,
    sanitize_media_label,
    sync_db_file_names,
    validate_media_label,
)
from MyVideoExplorer.settings.settings_state_helpers import (
    default_video_player_configs,
    is_valid_tag_name,
    normalize_tags,
    normalize_video_player_configs,
)
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filtering.filter_criteria_value import FilterCriterion
from MyVideoExplorer.utils.serialization.json_util import JsonUtil

# Use a package-local defaults directory so built-in defaults are versioned with
# the application instead of living only at the repo root. Runtime user settings
# still live in the working-directory cfg folder for easy local editing.
PACKAGE_CFG_DIR = Path(__file__).resolve().parent / "cfg"
CFG_DIR = Path("cfg")  # runtime CWD config dir
SETTINGS_STATE_FILE = CFG_DIR / "settings_state.json"
SETTINGS_APP_FILE = CFG_DIR / "settings_app.json"
SETTINGS_PLAYER_FILE = CFG_DIR / "settings_player.json"
SETTINGS_UI_FILE = CFG_DIR / "settings_ui.json"
SETTINGS_FILTER_FILE = CFG_DIR / "settings_filter.json"

DEFAULTS_STATE_FILE = PACKAGE_CFG_DIR / "defaults_state.json"
DEFAULTS_APP_FILE = PACKAGE_CFG_DIR / "defaults_app.json"
DEFAULTS_PLAYER_FILE = PACKAGE_CFG_DIR / "defaults_player.json"
DEFAULTS_UI_FILE = PACKAGE_CFG_DIR / "defaults_ui.json"
DEFAULTS_FILTER_FILE = PACKAGE_CFG_DIR / "defaults_filter.json"
DEFAULT_SHOW_LOADING_SCREEN = True
FONT_SIZE_OPTIONS = tuple(range(15, 26))
DEFAULT_FONT_SIZE = 18
COMPARE_WEIGHT_KEYS = (
    "bitrate",
    "audio_channels",
    "resolution",
    "codec",
    "file_size",
    "subtitles",
)
DEFAULT_COMPARE_WEIGHTS = dict(DEFAULT_QUALITY_WEIGHTS)
COMPARE_WEIGHT_MAX = 100

VIDEO_PLAYER_DEFAULTS = settings_state_helpers.VIDEO_PLAYER_DEFAULTS


class SettingsState(QObject):
    settings_changed = Signal(object)
    compare_weights_changed = Signal(object)
    window_size_changed = Signal(object)
    window_pos_changed = Signal(object)
    tags_changed = Signal()
    tag_counts_changed = Signal()
    filter_counts_changed = Signal()
    media_folder_selection_changed = Signal(object)

    def __init__(
        self,
        log_util: Any,
        filter_db_path: Path | str | None = None,
        db_service: MediaDatabaseService | None = None,
    ) -> None:
        super().__init__()

        self.log_util = log_util
        self.json_util = JsonUtil(self.log_util)

        self.prior_folder = ""
        self.app_pos = ""
        self.app_size = ""

        self.auto_select_folder = "auto_select_prior_folder"
        self.log_level = "info"
        self.launch_app_size = "app_size_1200x800"
        self.launch_app_pos = "app_pos_center_center"
        self.show_loading_screen = DEFAULT_SHOW_LOADING_SCREEN
        self.scan_media_timeout_seconds = DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS
        self.nfo_collapsed_by_default = False
        self.meta_collapsed_by_default = False
        self.video_player_configs = self._default_video_player_configs()

        self.media_configs: list[dict[str, Any]] = []
        self.compare_weights = dict(DEFAULT_COMPARE_WEIGHTS)
        self.scan_media_option = DEFAULT_SCAN_MEDIA_OPTION
        self.scan_meta_option = DEFAULT_SCAN_META_OPTION
        self.selected_media_folders: list[str] = []
        self.tags: list[dict[str, str]] = []
        self._db_enabled = False
        self.ffmpeg_path = ""
        self.saved_filters: list[SavedFilterRecord] = []
        self._load_settings()
        self._filter_update_batch_depth = 0
        self._filters_changed_in_batch = False
        self.filter_store = DbFilters(
            self,
            db_path=filter_db_path or DEFAULT_FILTER_DB_PATH,
            db_service=db_service,
        )
        legacy_filters = (
            self.saved_filters if isinstance(self.saved_filters, list) else []
        )
        self.saved_filters = migrate_legacy_filters(self.filter_store, legacy_filters)
        # Load playlist templates from JSON on startup
        self.saved_filters = load_playlists_from_json(
            self.filter_store,
            self.json_util,
            self.saved_filters,
            on_filters_changed=self._emit_filters_changed,
        )
        self.log_util.debug(f"__init__ {self.__class__.__name__}")

    @classmethod
    def prepare_startup(cls, log_util: Any) -> bool:
        """Load only the settings needed before showing the startup splash."""
        json_util = JsonUtil(log_util)
        app_data = cls._load_app_settings(json_util)
        cls._apply_ui_settings(cls._load_ui_settings(json_util))
        return app_data.get("show_loading_screen", DEFAULT_SHOW_LOADING_SCREEN)

    @staticmethod
    def _load_app_settings(json_util: JsonUtil) -> dict[str, Any]:
        app_data = json_util.load_json(DEFAULTS_APP_FILE)
        if SETTINGS_APP_FILE.exists():
            app_data.update(json_util.load_json(SETTINGS_APP_FILE))
        return app_data

    @staticmethod
    def _load_ui_settings(json_util: JsonUtil) -> dict[str, Any]:
        ui_data = json_util.load_json(DEFAULTS_UI_FILE)
        if SETTINGS_UI_FILE.exists():
            ui_data.update(json_util.load_json(SETTINGS_UI_FILE))
        return ui_data

    @staticmethod
    def _apply_ui_settings(ui_data: dict[str, Any]) -> None:
        APP_THEME.font_size = SettingsState._validated_font_size(
            ui_data.get("font_size", DEFAULT_FONT_SIZE)
        )
        APP_THEME.font_family = ui_data.get("app_font", APP_THEME.font_family)
        APP_THEME.indent_indicator = ui_data.get(
            "indent_indicator", APP_THEME.indent_indicator
        )

    @staticmethod
    def _validated_font_size(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            return DEFAULT_FONT_SIZE
        return value if value in FONT_SIZE_OPTIONS else DEFAULT_FONT_SIZE

    def _ensure_defaults(self) -> None:
        """Create user settings dir and package defaults if they don't exist."""
        if not CFG_DIR.exists():
            CFG_DIR.mkdir(parents=True)
        PACKAGE_CFG_DIR.mkdir(parents=True, exist_ok=True)

        state_defaults: dict[str, str] = {
            "prior_folder": "",
            "app_pos": "",
            "app_size": "",
        }
        app_defaults: dict[str, Any] = {
            "log_level": self.log_level,
            "auto_select_folder": self.auto_select_folder,
            "launch_app_size": self.launch_app_size,
            "launch_app_pos": self.launch_app_pos,
            "show_loading_screen": self.show_loading_screen,
            "scan_media_timeout_seconds": self.scan_media_timeout_seconds,
            "nfo_collapsed_by_default": self.nfo_collapsed_by_default,
            "meta_collapsed_by_default": self.meta_collapsed_by_default,
        }
        ui_defaults: dict[str, int | str] = {
            "font_size": DEFAULT_FONT_SIZE,
            "app_font": "Lato",
            "indent_indicator": "・",
        }
        media_defaults: dict[str, Any] = {
            "media_configs": self.media_configs,
            "db_enabled": self._db_enabled,
            "ffmpeg_path": self.ffmpeg_path,
            "scan_media_option": self.scan_media_option,
            "scan_meta_option": self.scan_meta_option,
            "compare_weights": dict(DEFAULT_COMPARE_WEIGHTS),
        }
        filter_defaults: dict[str, list[dict[str, Any]]] = {
            "saved_filters": self.saved_filters,
        }

        self.json_util.ensure_defaults(
            PACKAGE_CFG_DIR, DEFAULTS_STATE_FILE, state_defaults
        )
        self.json_util.ensure_defaults(PACKAGE_CFG_DIR, DEFAULTS_APP_FILE, app_defaults)
        player_defaults = {"video_player_configs": self.video_player_configs}
        self.json_util.ensure_defaults(
            PACKAGE_CFG_DIR, DEFAULTS_PLAYER_FILE, player_defaults
        )
        self.json_util.ensure_defaults(PACKAGE_CFG_DIR, DEFAULTS_UI_FILE, ui_defaults)
        self.json_util.ensure_defaults(
            PACKAGE_CFG_DIR, DEFAULTS_MEDIA_FILE, media_defaults
        )
        self.json_util.ensure_defaults(
            PACKAGE_CFG_DIR, DEFAULTS_FILTER_FILE, filter_defaults
        )

        if not SETTINGS_APP_FILE.exists() and DEFAULTS_APP_FILE.exists():
            try:
                CFG_DIR.mkdir(parents=True, exist_ok=True)
                shutil.copy2(DEFAULTS_APP_FILE, SETTINGS_APP_FILE)
            except OSError as e:
                self.log_util.error(
                    f"Failed to create {SETTINGS_APP_FILE} from {DEFAULTS_APP_FILE}: {e}"
                )

    def _load_settings(self) -> None:
        """Load settings from split json files, falling back to split defaults."""
        self._ensure_defaults()

        # Load State Settings
        state_data = self.json_util.load_json(DEFAULTS_STATE_FILE)
        if SETTINGS_STATE_FILE.exists():
            state_data.update(self.json_util.load_json(SETTINGS_STATE_FILE))

        self.prior_folder = FileUtils.normalize_path(state_data.get("prior_folder", ""))
        self.app_size = state_data.get("app_size", "")
        self.app_pos = state_data.get("app_pos", "")

        # Load App Settings
        app_data = self._load_app_settings(self.json_util)

        self.log_level = app_data.get("log_level", self.log_level)
        self.auto_select_folder = app_data.get(
            "auto_select_folder", "auto_select_prior_folder"
        )
        self.launch_app_size = app_data.get("launch_app_size", "app_size_1200x800")
        self.launch_app_pos = app_data.get("launch_app_pos", "app_pos_center_center")
        self.show_loading_screen = app_data.get(
            "show_loading_screen", DEFAULT_SHOW_LOADING_SCREEN
        )
        self.scan_media_timeout_seconds = self._validated_scan_media_timeout(
            app_data.get(
                "scan_media_timeout_seconds", DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS
            )
        )
        self.nfo_collapsed_by_default = app_data.get("nfo_collapsed_by_default", False)
        self.meta_collapsed_by_default = app_data.get(
            "meta_collapsed_by_default", False
        )
        self._load_player_settings(app_data)

        # Load UI Settings
        ui_data = self._load_ui_settings(self.json_util)
        self._apply_ui_settings(ui_data)

        # Load Media Settings
        media_data = self.json_util.load_json(DEFAULTS_MEDIA_FILE)
        if SETTINGS_MEDIA_FILE.exists():
            media_data.update(self.json_util.load_json(SETTINGS_MEDIA_FILE))
        self.media_configs = normalize_media_config_paths(
            media_data.get("media_configs", self.media_configs),
            fallback_configs=self.media_configs,
        )
        self._db_enabled = media_data.get("db_enabled", self._db_enabled)
        self.ffmpeg_path = media_data.get("ffmpeg_path", "")
        self.compare_weights = self._validated_compare_weights(
            media_data.get("compare_weights", DEFAULT_COMPARE_WEIGHTS)
        )
        self.scan_media_option = self._validated_scan_media_option(
            media_data.get("scan_media_option", DEFAULT_SCAN_MEDIA_OPTION)
        )
        self.scan_meta_option = self._validated_scan_meta_option(
            media_data.get("scan_meta_option", DEFAULT_SCAN_META_OPTION)
        )
        ensure_media_icons(self.media_configs)

        # Load Filter Settings
        filter_data = self.json_util.load_json(DEFAULTS_FILTER_FILE)
        if SETTINGS_FILTER_FILE.exists():
            filter_data.update(self.json_util.load_json(SETTINGS_FILTER_FILE))
        self.saved_filters = filter_data.get("saved_filters", self.saved_filters)

        # Migration: if saved_filters is a dict, convert it to a list of dicts
        if isinstance(self.saved_filters, dict):
            new_filters: list[dict[str, Any]] = []
            for name, filters in self.saved_filters.items():
                new_filters.append({"name": name, "filters": filters})
            self.saved_filters = new_filters

    def save_state(self, settings: dict[str, str]) -> None:
        """Save only App tab settings."""
        self._ensure_defaults()

        state_settings: dict[str, str] = {
            "prior_folder": FileUtils.normalize_path(settings.get("prior_folder", "")),
            "app_size": settings.get("app_size", ""),
            "app_pos": settings.get("app_pos", ""),
        }

        # Backup then save
        self.json_util.backup_file(SETTINGS_STATE_FILE, max_backups=5)
        self.json_util.save_json(SETTINGS_STATE_FILE, state_settings)

    def save_app(self) -> None:
        """Save only App tab settings."""
        self._ensure_defaults()

        app_settings: dict[str, Any] = {
            "log_level": self.log_level,
            "auto_select_folder": self.auto_select_folder,
            "launch_app_size": self.launch_app_size,
            "launch_app_pos": self.launch_app_pos,
            "show_loading_screen": self.show_loading_screen,
            "scan_media_timeout_seconds": self.scan_media_timeout_seconds,
            "nfo_collapsed_by_default": self.nfo_collapsed_by_default,
            "meta_collapsed_by_default": self.meta_collapsed_by_default,
        }

        # Backup then save
        self.json_util.backup_file(SETTINGS_APP_FILE, max_backups=5)
        self.json_util.save_json(SETTINGS_APP_FILE, app_settings)

    def save_player(self) -> None:
        """Persist configured video-player settings separately from app settings."""
        self._ensure_defaults()
        self.json_util.backup_file(SETTINGS_PLAYER_FILE, max_backups=5)
        self.json_util.save_json(
            SETTINGS_PLAYER_FILE,
            {"video_player_configs": self.video_player_configs},
        )

    def save_ui(self) -> None:
        """Persist UI settings to file."""
        self._ensure_defaults()

        settings_data = {
            "font_size": APP_THEME.font_size,
            "app_font": APP_THEME.font_family,
            "indent_indicator": APP_THEME.indent_indicator,
        }

        # Backup then save
        self.json_util.backup_file(SETTINGS_UI_FILE, max_backups=5)
        self.json_util.save_json(SETTINGS_UI_FILE, settings_data)

    def save_media(self) -> None:
        """Save only Media tab settings."""
        self._ensure_defaults()
        self._normalize_media_config_paths()
        self.scan_media_option = self._validated_scan_media_option(
            self.scan_media_option
        )
        self.scan_meta_option = self._validated_scan_meta_option(self.scan_meta_option)
        self.compare_weights = self._validated_compare_weights(self.compare_weights)

        media_settings: dict[str, Any] = {
            "media_configs": self.media_configs,
            "db_enabled": self._db_enabled,
            "ffmpeg_path": self.ffmpeg_path,
            "scan_media_option": self.scan_media_option,
            "scan_meta_option": self.scan_meta_option,
            "compare_weights": dict(self.compare_weights),
        }

        self.log_util.info(f"Saving media_settings: {media_settings}")
        # Backup then save
        self.json_util.backup_file(SETTINGS_MEDIA_FILE, max_backups=5)
        self.json_util.save_json(SETTINGS_MEDIA_FILE, media_settings)

    def save_filters(self) -> None:
        """Persist the saved filters in the filter catalog database."""
        self._ensure_defaults()
        self.filter_store.replace_all(self.saved_filters)
        self.saved_filters = self.filter_store.list_filters()
        self._record_filters_changed()

    @contextmanager
    def batch_filter_updates(self) -> Generator[None]:
        """Coalesce saved-filter mutations into one change notification."""
        self._filter_update_batch_depth += 1
        try:
            yield
        finally:
            self._filter_update_batch_depth -= 1
            if self._filter_update_batch_depth == 0:
                if self._filters_changed_in_batch:
                    self._filters_changed_in_batch = False
                    self._emit_filters_changed()
                else:
                    self._filters_changed_in_batch = False

    def _record_filters_changed(self) -> None:
        if self._filter_update_batch_depth > 0:
            self._filters_changed_in_batch = True
        else:
            self._emit_filters_changed()

    def _emit_filters_changed(self) -> None:
        self.settings_changed.emit(
            SignalPayload(
                data=None,
                sender=self.__class__.__name__,
                name="Settings Changed",
                description="Filter settings were saved.",
                flow=SignalFlow.COMPONENT_INTERACTION,
            )
        )

    @staticmethod
    def is_valid_tag_name(tag: str) -> bool:
        """Check if a tag name matches the shared name validation pattern."""
        return is_valid_tag_name(tag)

    @staticmethod
    def normalize_tags(tags: Any) -> list[dict[str, str]]:
        return normalize_tags(tags)

    def add_tag(self, tag: str, color: str = "#808080") -> bool:
        clean_tag = tag.strip()
        if (
            not clean_tag
            or not SettingsState.is_valid_tag_name(clean_tag)
            or any(item["tag"].casefold() == clean_tag.casefold() for item in self.tags)
        ):
            return False
        self.tags.append(self.normalize_tags([{"tag": clean_tag, "color": color}])[0])
        self.tags_changed.emit()
        return True

    def set_tags(self, tags: list[dict[str, str]]) -> None:
        self.tags = self.normalize_tags(tags)
        self.tags_changed.emit()

    def load_ui(self) -> None:
        """Reload UI settings from file."""
        self._apply_ui_settings(self._load_ui_settings(self.json_util))

    def load_app(self) -> None:
        """Reload App settings from file."""
        if not SETTINGS_APP_FILE.exists() and DEFAULTS_APP_FILE.exists():
            try:
                CFG_DIR.mkdir(parents=True, exist_ok=True)
                shutil.copy2(DEFAULTS_APP_FILE, SETTINGS_APP_FILE)
            except OSError as e:
                self.log_util.error(
                    f"Failed to create {SETTINGS_APP_FILE} from {DEFAULTS_APP_FILE}: {e}"
                )
        app_data = self.json_util.load_json(DEFAULTS_APP_FILE)
        if SETTINGS_APP_FILE.exists():
            app_data.update(self.json_util.load_json(SETTINGS_APP_FILE))
        self.log_level = app_data.get("log_level", self.log_level)
        self.auto_select_folder = app_data.get(
            "auto_select_folder", "auto_select_prior_folder"
        )
        self.launch_app_size = app_data.get("launch_app_size", "app_size_1200x800")
        self.launch_app_pos = app_data.get("launch_app_pos", "app_pos_last")
        self.show_loading_screen = app_data.get("show_loading_screen", True)
        self.scan_media_timeout_seconds = self._validated_scan_media_timeout(
            app_data.get(
                "scan_media_timeout_seconds", DEFAULT_SCAN_MEDIA_TIMEOUT_SECONDS
            )
        )
        self.nfo_collapsed_by_default = app_data.get("nfo_collapsed_by_default", False)
        self.meta_collapsed_by_default = app_data.get(
            "meta_collapsed_by_default", False
        )

    def load_player(self) -> None:
        """Reload configured video players from their settings file."""
        self._ensure_defaults()
        app_data = self.json_util.load_json(DEFAULTS_APP_FILE)
        if SETTINGS_APP_FILE.exists():
            app_data.update(self.json_util.load_json(SETTINGS_APP_FILE))
        self._load_player_settings(app_data)

    def _load_player_settings(self, legacy_app_data: dict[str, Any]) -> None:
        player_data = self.json_util.load_json(DEFAULTS_PLAYER_FILE)
        if SETTINGS_PLAYER_FILE.exists():
            player_data.update(self.json_util.load_json(SETTINGS_PLAYER_FILE))
        legacy_configs = legacy_app_data.get("video_player_configs")
        if not SETTINGS_PLAYER_FILE.exists() and legacy_configs is not None:
            player_data["video_player_configs"] = legacy_configs
        self.video_player_configs = self._normalize_video_player_configs(
            player_data.get("video_player_configs")
        )

    @staticmethod
    def _default_video_player_configs() -> list[dict[str, Any]]:
        return default_video_player_configs()

    @classmethod
    def _normalize_video_player_configs(cls, value: Any) -> list[dict[str, Any]]:
        return normalize_video_player_configs(value)

    @staticmethod
    def _validated_scan_media_timeout(value: Any) -> int:
        return validated_scan_media_timeout(value)

    @staticmethod
    def _validated_scan_media_option(value: Any) -> str:
        return validated_scan_media_option(value)

    @staticmethod
    def _validated_scan_meta_option(value: Any) -> str:
        return validated_scan_meta_option(value)

    @staticmethod
    def _validated_compare_weights(value: Any) -> dict[str, int]:
        weights = value if isinstance(value, dict) else {}
        return {
            key: weight
            if isinstance((weight := weights.get(key)), int)
            and not isinstance(weight, bool)
            and 0 <= weight <= COMPARE_WEIGHT_MAX
            else DEFAULT_COMPARE_WEIGHTS[key]
            for key in COMPARE_WEIGHT_KEYS
        }

    def set_compare_weights(self, value: Any) -> None:
        """Set validated quality weights and notify interested compare views."""
        weights = self._validated_compare_weights(value)
        if weights == self.compare_weights:
            return
        self.compare_weights = weights
        self.compare_weights_changed.emit(dict(weights))

    def load_media(self) -> None:
        """Reload Media settings from file."""
        media_data = load_media_settings(
            self.json_util,
            current_configs=self.media_configs,
            current_db_enabled=True,
            settings_file=SETTINGS_MEDIA_FILE,
            defaults_file=DEFAULTS_MEDIA_FILE,
        )
        self.media_configs = media_data["media_configs"]
        self.log_util.info(f"Loaded media_configs: {self.media_configs}")
        self._db_enabled = media_data.get("db_enabled", True)
        self.ffmpeg_path = media_data.get("ffmpeg_path", "")
        self.scan_media_option = self._validated_scan_media_option(
            media_data.get("scan_media_option", DEFAULT_SCAN_MEDIA_OPTION)
        )
        self.scan_meta_option = self._validated_scan_meta_option(
            media_data.get("scan_meta_option", DEFAULT_SCAN_META_OPTION)
        )
        self.set_compare_weights(
            media_data.get("compare_weights", DEFAULT_COMPARE_WEIGHTS)
        )
        # Ensure each folder config has an icon
        for config in self.media_configs:
            if "icon" not in config:
                config["icon"] = "fa6s.folder"

    def _normalize_media_config_paths(self) -> None:
        self.media_configs = normalize_media_config_paths(
            self.media_configs,
            fallback_configs=self.media_configs,
        )

    def load_filters(self) -> None:
        """Reload saved filters from the database-backed catalog."""
        self.saved_filters = self.filter_store.list_filters()

    def save_filter(
        self,
        name: str,
        filter_cfg: Sequence[FilterCriterion],
        original_name: str | None = None,
        sort_option: str = "default",
        manual_items: list[dict[str, Any]] | None = None,
        group_id: int | None | _UnsetValue = GROUP_ID_UNSET,
        is_system: bool = False,
        is_visible: bool = True,
    ) -> None:
        """
        Saves a named filter configuration.

        Args:
            name: Filter name to store.
            filter_cfg: Filter criteria list.
            original_name: Previous name when renaming, so the existing entry is
                replaced in place instead of a duplicate being appended.
            sort_option: Result ordering mode for this saved filter.
            manual_items: Ordered video identities to persist when Manual is selected.
            group_id: Optional filter group assignment.
            is_system: Whether this filter is app-defined (protected from editing).
            is_visible: Whether this filter appears in the navigation combo.
        """
        self.filter_store.save_filter(
            name,
            filter_cfg,
            original_name,
            sort_option=sort_option,
            manual_items=manual_items,
            group_id=group_id,
            is_system=is_system,
            is_visible=is_visible,
        )
        self.saved_filters = self.filter_store.list_filters()
        self._record_filters_changed()

    @Slot(object)
    def publish_filter_import_result(self, result: FilterImportResult) -> None:
        """Publish a worker-built filter snapshot on the settings-state thread."""
        self.saved_filters = list(result.saved_filters)
        self._record_filters_changed()

    def delete_filter(self, name: str) -> None:
        """Delete a named filter configuration from the catalog."""
        self.filter_store.delete_filter(name)
        self.saved_filters = self.filter_store.list_filters()
        self._record_filters_changed()

    def set_filter_visibility(self, name: str, is_visible: bool) -> None:
        """Update the visibility flag for a saved filter."""
        self.filter_store.set_filter_visibility(name, is_visible)
        self.saved_filters = self.filter_store.list_filters()
        self._record_filters_changed()

    def set_filter_group(self, name: str, group_id: int | None) -> None:
        """Update the group assignment for a saved filter."""
        self.filter_store.set_filter_group(name, group_id)
        self.saved_filters = self.filter_store.list_filters()
        self._record_filters_changed()

    def list_filter_groups(self) -> list[dict[str, Any]]:
        """Return all filter groups with their filter counts."""
        return self.filter_store.list_groups()

    def create_filter_group(self, name: str) -> int:
        """Create a new user-defined filter group and return its group_id."""
        return self.filter_store.create_group(name)

    def rename_filter_group(self, group_id: int, new_name: str) -> None:
        """Rename a filter group."""
        self.filter_store.rename_group(group_id, new_name)

    def delete_filter_group(self, group_id: int) -> None:
        """Delete a user-created filter group and ungroup its filters."""
        self.filter_store.delete_group(group_id)

    @staticmethod
    def sanitize_media_label(label: Any) -> str:
        """Sanitize a media folder label for use in database file names."""
        return sanitize_media_label(label)

    @staticmethod
    def validate_media_label(label: str) -> tuple[bool, str]:
        """Validate a media folder label using the shared name validation."""
        return validate_media_label(label)

    def get_db_path(
        self, folder_config: dict[str, Any], label_override: str | None = None
    ) -> str:
        return get_db_path(folder_config, label_override)

    def validate_media_configs(self, media_configs: list[dict[str, Any]]) -> list[str]:
        """Validate media folder configs; returns human-readable errors."""
        return validate_media_configs_slice(media_configs)

    def rename_db_for_media_config(self, media_config: dict[str, Any]) -> None:
        rename_db_for_media_config(media_config)

    def sync_db_file_names(self, media_configs: list[dict[str, Any]]) -> None:
        sync_db_file_names(media_configs)

    def db_enabled(self) -> bool:
        # Check if the setting is 'Yes' (True)
        if not self._db_enabled:
            return False

        # Check if at least one DB exists
        for media_config in self.media_configs:
            db_path = self.get_db_path(media_config)
            if Path(db_path).exists():
                return True
        return False

    def set_db_enabled(self, enabled: bool) -> None:
        """Set the persisted db_enabled preference (independent of DB existence)."""
        self._db_enabled = bool(enabled)

    def save_settings(self) -> None:
        """Save all tabs' settings"""
        self.save_app()
        self.save_player()
        self.save_ui()
        self.save_media()
        self.save_filters()
