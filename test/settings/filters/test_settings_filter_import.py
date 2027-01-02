from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from MyVideoExplorer.db.filters.db_filters import DbFilters
from MyVideoExplorer.settings.filters.settings_filter_import import (
    load_playlists_from_json,
    migrate_legacy_filters,
)
from MyVideoExplorer.utils.serialization.json_util import JsonUtil


@pytest.fixture
def filter_store(tmp_path):
    return DbFilters(MagicMock(), db_path=tmp_path / "filter_catalog.db")


def test_packaged_playlist_templates_should_load_with_group_and_visibility(
    filter_store,
):
    filters = load_playlists_from_json(filter_store, JsonUtil(MagicMock()))
    by_name = {item["name"]: item for item in filters}

    assert by_name["Sci-Fi Classics"]["group_name"] == "Playlists"
    assert by_name["Sci-Fi Classics"]["is_visible"] is True
    assert by_name["Action Favorites"]["group_name"] == "Playlists"
    assert by_name["Action Favorites"]["is_visible"] is True
    playlists_group = next(
        group for group in filter_store.list_groups() if group["name"] == "Playlists"
    )
    assert playlists_group["is_system"] is True


def test_playlist_import_should_reuse_existing_group_case_insensitively(filter_store):
    existing_group_id = filter_store.create_group("playlists")

    load_playlists_from_json(filter_store, JsonUtil(MagicMock()))

    group = next(
        group
        for group in filter_store.list_groups()
        if group["group_id"] == existing_group_id
    )
    assert group["is_system"] is False


def test_flat_playlist_array_should_load_through_json_value_api(
    filter_store, monkeypatch, tmp_path
):
    playlist_file = tmp_path / "playlists.json"
    playlist_file.write_text(
        json.dumps(
            [
                {
                    "name": "Array Playlist",
                    "filters": [{"filter": "Title", "value": "Array"}],
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_import.PLAYLISTS_FILE",
        playlist_file,
    )

    filters = load_playlists_from_json(filter_store, JsonUtil(MagicMock()))

    playlist = next(item for item in filters if item["name"] == "Array Playlist")
    assert playlist["filters"] == [{"filter": "Title", "value": "Array"}]


def test_playlist_import_should_not_overwrite_or_delete_user_filters(
    filter_store, monkeypatch, tmp_path
):
    user_criteria = [{"filter": "Title", "value": "My version"}]
    filter_store.save_filter("SCI-FI CLASSICS", user_criteria)
    filter_store.save_filter("Keep Me", user_criteria)
    playlist_file = tmp_path / "playlists.json"
    playlist_file.write_text(
        json.dumps(
            {
                "playlists": [
                    {
                        "name": "Sci-Fi Classics",
                        "filters": [{"filter": "Title", "value": "Template"}],
                    },
                    {"name": "keep me", "action": "delete"},
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_import.PLAYLISTS_FILE",
        playlist_file,
    )

    filters = load_playlists_from_json(filter_store, JsonUtil(MagicMock()))
    by_name = {item["name"].casefold(): item for item in filters}

    assert by_name["sci-fi classics"]["filters"] == user_criteria
    assert by_name["sci-fi classics"]["is_system"] is False
    assert by_name["keep me"]["filters"] == user_criteria
    assert by_name["keep me"]["is_system"] is False


def test_packaged_playlist_import_should_continue_after_one_template_fails(
    filter_store, monkeypatch, tmp_path
):
    playlist_file = tmp_path / "playlists.json"
    playlist_file.write_text(
        json.dumps(
            {
                "playlists": [
                    {
                        "name": "Broken Template",
                        "filters": [{"filter": "Title", "value": "broken"}],
                    },
                    {
                        "name": "Good Template",
                        "filters": [{"filter": "Title", "value": "good"}],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "MyVideoExplorer.settings.filters.settings_filter_import.PLAYLISTS_FILE",
        playlist_file,
    )
    original_save_filter = filter_store.save_filter

    def fail_one_template(name, *args, **kwargs):
        if name == "Broken Template":
            raise RuntimeError("Template write unavailable")
        return original_save_filter(name, *args, **kwargs)

    monkeypatch.setattr(filter_store, "save_filter", fail_one_template)

    filters = load_playlists_from_json(filter_store, JsonUtil(MagicMock()))

    assert [item["name"] for item in filters] == ["Good Template"]


def test_legacy_filter_migration_should_import_once_without_replacing_catalog(
    filter_store,
):
    existing_criteria = [{"filter": "Title", "value": "Catalog version"}]
    filter_store.save_filter("Existing", existing_criteria)
    legacy_filters = [
        {"name": "existing", "filters": [{"filter": "Title", "value": "Legacy"}]},
        {
            "name": "Legacy Only",
            "filters": [{"filter": "Folder", "value": "legacy"}],
        },
    ]

    first_load = migrate_legacy_filters(filter_store, legacy_filters)
    imported = next(item for item in first_load if item["name"] == "Legacy Only")
    assert imported["filters"] == legacy_filters[1]["filters"]
    assert (
        next(item for item in first_load if item["name"] == "Existing")["filters"]
        == existing_criteria
    )

    filter_store.delete_filter("Legacy Only")
    second_load = migrate_legacy_filters(filter_store, legacy_filters)

    assert all(item["name"] != "Legacy Only" for item in second_load)


def test_settings_state_should_migrate_legacy_filters_and_load_templates(
    monkeypatch, tmp_path
):
    from MyVideoExplorer.settings import settings_state as settings_state_module
    from MyVideoExplorer.settings.settings_state import SettingsState

    config_dir = tmp_path / "cfg"
    package_dir = tmp_path / "package_cfg"
    config_dir.mkdir()
    package_dir.mkdir()
    monkeypatch.setattr(settings_state_module, "CFG_DIR", config_dir)
    monkeypatch.setattr(settings_state_module, "PACKAGE_CFG_DIR", package_dir)
    for file_name, default_name in (
        ("SETTINGS_STATE_FILE", "settings_state.json"),
        ("SETTINGS_APP_FILE", "settings_app.json"),
        ("SETTINGS_PLAYER_FILE", "settings_player.json"),
        ("SETTINGS_UI_FILE", "settings_ui.json"),
        ("SETTINGS_MEDIA_FILE", "settings_media.json"),
        ("SETTINGS_FILTER_FILE", "settings_filter.json"),
    ):
        monkeypatch.setattr(settings_state_module, file_name, config_dir / default_name)
    for file_name, default_name in (
        ("DEFAULTS_STATE_FILE", "defaults_state.json"),
        ("DEFAULTS_APP_FILE", "defaults_app.json"),
        ("DEFAULTS_PLAYER_FILE", "defaults_player.json"),
        ("DEFAULTS_UI_FILE", "defaults_ui.json"),
        ("DEFAULTS_MEDIA_FILE", "defaults_media.json"),
        ("DEFAULTS_FILTER_FILE", "defaults_filter.json"),
    ):
        monkeypatch.setattr(
            settings_state_module, file_name, package_dir / default_name
        )

    settings_file = settings_state_module.SETTINGS_FILTER_FILE
    settings_file.write_text(
        json.dumps(
            {
                "saved_filters": [
                    {
                        "name": "Legacy Startup",
                        "filters": [{"filter": "Title", "value": "Old"}],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    catalog_path = tmp_path / "filter_catalog.db"
    state = SettingsState(MagicMock(), filter_db_path=catalog_path)
    names = {item["name"] for item in state.saved_filters}

    assert "Legacy Startup" in names
    assert "Sci-Fi Classics" in names
    assert "Action Favorites" in names

    state.filter_store.delete_filter("Legacy Startup")
    restarted_state = SettingsState(MagicMock(), filter_db_path=catalog_path)

    assert all(
        item["name"] != "Legacy Startup" for item in restarted_state.saved_filters
    )
