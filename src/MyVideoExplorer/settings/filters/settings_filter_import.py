from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from MyVideoExplorer.db.filters.saved_filter import SavedFilterRecord

# Package-local defaults directory where built-in config files live.
PACKAGE_CFG_DIR = Path(__file__).resolve().parent.parent / "cfg"
PLAYLISTS_FILE = PACKAGE_CFG_DIR / "filters_playlists.json"
LEGACY_FILTER_MIGRATION_KEY = "legacy_settings_filters_v1"
logger = logging.getLogger(__name__)


def migrate_legacy_filters(
    filter_store: Any, legacy_filters: list[dict[str, Any]]
) -> list[SavedFilterRecord]:
    """Import old JSON filters once without replacing catalog-owned records."""
    if filter_store.is_data_migration_complete(LEGACY_FILTER_MIGRATION_KEY):
        return filter_store.list_filters()

    existing_by_name = {
        str(item.get("name", "")).casefold(): item
        for item in filter_store.list_filters()
    }
    groups = filter_store.list_groups()
    group_ids = {int(group["group_id"]) for group in groups}
    group_names = {
        str(group["name"]).casefold(): int(group["group_id"]) for group in groups
    }
    migration_complete = True

    for record in legacy_filters:
        if not isinstance(record, dict):
            logger.warning("Skipping malformed legacy filter record: %r", record)
            migration_complete = False
            continue

        name = str(record.get("name", "")).strip()
        criteria = record.get("filters", [])
        if not name or not isinstance(criteria, list):
            logger.warning("Skipping incomplete legacy filter record: %r", record)
            migration_complete = False
            continue

        name_key = name.casefold()
        if name_key in existing_by_name:
            continue

        group_id: int | None = None
        legacy_group_id = record.get("group_id")
        if legacy_group_id is not None:
            try:
                candidate_group_id = int(legacy_group_id)
            except TypeError, ValueError:
                candidate_group_id = -1
            if candidate_group_id in group_ids:
                group_id = candidate_group_id
        if group_id is None:
            group_name = str(record.get("group_name", record.get("group", "")))
            group_id = group_names.get(group_name.casefold())

        sort_option = str(record.get("sort_option", "default"))
        manual_items = record.get("manual_items")
        if not isinstance(manual_items, list):
            manual_items = None
        try:
            filter_store.save_filter(
                name,
                criteria,
                sort_option=sort_option,
                manual_items=manual_items,
                group_id=group_id,
                is_system=False,
                is_visible=bool(record.get("is_visible", True)),
            )
        except Exception:
            logger.exception("Unable to migrate legacy filter '%s'", name)
            migration_complete = False
            continue
        existing_by_name[name_key] = {"name": name, "is_system": False}

    if migration_complete:
        filter_store.mark_data_migration_complete(LEGACY_FILTER_MIGRATION_KEY)
    return filter_store.list_filters()


def load_playlists_from_json(
    filter_store: Any,
    json_util: Any,
    saved_filters: list[SavedFilterRecord] | None = None,
    on_filters_changed: Any = None,
) -> list[SavedFilterRecord]:
    """Load playlist templates from JSON and sync them as system filters.

    Reads the predefined playlist templates from ``filters_playlists.json``
    and synchronizes them as system filters.  Each playlist entry specifies
    its own group via the ``group`` field.  If a filter with the same name
    already exists and is marked ``is_system=True``, it is updated.  If the
    entry contains ``"action": "delete"``, the filter is removed if found.

    Args:
        filter_store: A ``DbFilters`` instance for persistence operations.
        json_util: A ``JsonUtil`` instance for loading JSON files.
        saved_filters: Optional current filter list (used only for return).
        on_filters_changed: Optional callable to invoke after sync completes.

    Returns:
        The refreshed list of all filters after sync.
    """
    if not PLAYLISTS_FILE.exists():
        return _refresh_filters(filter_store, saved_filters, on_filters_changed)

    data = json_util.load_json_value(PLAYLISTS_FILE)

    # Support both formats: flat array or {"playlists": [...]}
    playlists = (
        data
        if isinstance(data, list)
        else data.get("playlists", [])
        if isinstance(data, dict)
        else []
    )

    if not playlists:
        return _refresh_filters(filter_store, saved_filters, on_filters_changed)

    # Build a group name -> group_id cache
    groups = filter_store.list_groups()
    group_cache: dict[str, int] = {
        str(group["name"]).casefold(): int(group["group_id"]) for group in groups
    }

    def ensure_group(name: str) -> int:
        """Return the group_id for *name*, creating it if missing."""
        group_key = name.casefold()
        if group_key in group_cache:
            return group_cache[group_key]
        group_id = filter_store.create_group(name)
        group_cache[group_key] = group_id
        # Mark as system group
        with filter_store._connect() as con:
            con.execute(
                "UPDATE filter_groups SET is_system = TRUE WHERE group_id = ?",
                (group_id,),
            )
        return group_id

    # Collect all existing filters for update/delete matching
    existing_filters = filter_store.list_filters()
    existing_by_name: dict[str, dict[str, Any]] = {
        f["name"].casefold(): f for f in existing_filters
    }

    for playlist in playlists:
        if not isinstance(playlist, dict):
            continue
        name = str(playlist.get("name", "")).strip()
        if not name:
            continue

        # Handle delete action
        action = str(playlist.get("action", "")).strip().lower()
        if action == "delete":
            existing = existing_by_name.get(name.casefold())
            if existing is not None and existing.get("is_system", False):
                try:
                    filter_store.delete_filter(str(existing["name"]))
                except Exception:
                    logger.exception("Failed to delete system playlist '%s'", name)
                else:
                    existing_by_name.pop(name.casefold(), None)
            continue

        filters = playlist.get("filters", [])
        if not isinstance(filters, list):
            continue
        sort_option = playlist.get("sort_option", "default")
        group_name = str(
            playlist.get("group", playlist.get("group_name", "Playlists"))
        ).strip()
        if not group_name:
            group_name = "Playlists"
        if not filters:
            continue

        existing = existing_by_name.get(name.casefold())
        if existing is not None and not existing.get("is_system", False):
            logger.info(
                "Skipping system playlist '%s' because a user filter owns that name",
                name,
            )
            continue

        try:
            group_id = ensure_group(group_name)
            saved_name = str(existing["name"]) if existing is not None else name
            original_name = saved_name if existing is not None else None
            filter_store.save_filter(
                saved_name,
                filters,
                original_name=original_name,
                sort_option=sort_option,
                group_id=group_id,
                is_system=True,
                is_visible=bool(playlist.get("is_visible", True)),
            )
        except Exception:
            logger.exception("Failed to synchronize system playlist '%s'", name)
            continue
        existing_by_name[name.casefold()] = {
            "name": saved_name,
            "is_system": True,
        }

    return _refresh_filters(filter_store, saved_filters, on_filters_changed)


def _refresh_filters(
    filter_store: Any,
    saved_filters: list[SavedFilterRecord] | None,
    on_filters_changed: Any,
) -> list[SavedFilterRecord]:
    """Refresh the filter list and optionally emit a changed signal."""
    filters = filter_store.list_filters()
    if on_filters_changed is not None:
        on_filters_changed()
    return filters
