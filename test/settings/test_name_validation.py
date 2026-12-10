from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import MyVideoExplorer.settings.settings_state as ss
from MyVideoExplorer.db.db_filters import DbFilters
from MyVideoExplorer.settings.settings_state import SettingsState
from MyVideoExplorer.tag_cloud.tag_util import validate_name

# --- validate_name tests ---


def test_validate_name_accepts_valid_names():
    assert validate_name("Action") == (True, "")
    assert validate_name("My-Filter") == (True, "")
    assert validate_name("test_123") == (True, "")
    assert validate_name("a!b@c#") == (True, "")
    assert validate_name("name(with)parens") == (True, "")
    assert validate_name("---") == (True, "")
    assert validate_name("___") == (True, "")


def test_validate_name_rejects_slashes():
    is_valid, _ = validate_name("path/to")
    assert is_valid is False
    is_valid, _ = validate_name("back\\slash")
    assert is_valid is False


def test_validate_name_rejects_quotes():
    is_valid, _ = validate_name("it's")
    assert is_valid is False
    is_valid, _ = validate_name('say "hello"')
    assert is_valid is False


def test_validate_name_rejects_empty():
    is_valid, msg = validate_name("")
    assert is_valid is False
    assert "cannot be empty" in msg
    is_valid, msg = validate_name("   ")
    assert is_valid is False


# --- SettingsState media config validation tests ---


def _make_settings_state(tmp_path: Path) -> SettingsState:
    """Create a SettingsState with paths pointing to tmp_path."""
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ss, "CFG_DIR", cfg_dir)
        patch.setattr(ss, "PACKAGE_CFG_DIR", cfg_dir / "defaults")
        for name in (
            "SETTINGS_STATE_FILE",
            "SETTINGS_APP_FILE",
            "SETTINGS_PLAYER_FILE",
            "SETTINGS_UI_FILE",
            "SETTINGS_MEDIA_FILE",
            "SETTINGS_FILTER_FILE",
        ):
            patch.setattr(
                ss, name, cfg_dir / f"{name.removeprefix('SETTINGS_').lower()}.json"
            )
        for name in (
            "DEFAULTS_STATE_FILE",
            "DEFAULTS_APP_FILE",
            "DEFAULTS_PLAYER_FILE",
            "DEFAULTS_UI_FILE",
            "DEFAULTS_MEDIA_FILE",
            "DEFAULTS_FILTER_FILE",
        ):
            patch.setattr(
                ss,
                name,
                cfg_dir / "defaults" / f"{name.removeprefix('DEFAULTS_').lower()}.json",
            )
        return SettingsState(MagicMock(), filter_db_path=tmp_path / "filter.db")


def test_make_settings_state_should_restore_all_module_paths(tmp_path):
    names = [
        name
        for name in vars(ss)
        if name in {"CFG_DIR", "PACKAGE_CFG_DIR"}
        or name.startswith(("SETTINGS_", "DEFAULTS_"))
        and name.endswith("_FILE")
    ]
    original = {name: getattr(ss, name) for name in names}
    _make_settings_state(tmp_path)
    assert {name: getattr(ss, name) for name in names} == original


def test_settings_state_construction_should_preserve_project_sentinels(tmp_path):
    project_paths = (
        Path("cfg/settings_app.json"),
        Path("cfg/settings_media.json"),
        Path("db/filter_catalog.db"),
        Path("db/media_Test.db"),
    )

    def snapshot() -> dict[Path, tuple[bool, str | tuple[int, int] | None]]:
        result: dict[Path, tuple[bool, str | tuple[int, int] | None]] = {}
        for path in project_paths:
            if not path.exists():
                result[path] = (False, None)
            elif path.suffix == ".db":
                stat = path.stat()
                result[path] = (True, (stat.st_size, stat.st_mtime_ns))
            else:
                result[path] = (
                    True,
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                )
        return result

    before = snapshot()
    state = _make_settings_state(tmp_path)
    after = snapshot()

    assert state.filter_store.db_path == tmp_path / "filter.db"
    assert after == before


def test_validate_media_configs_detects_duplicate_paths(tmp_path):
    state = _make_settings_state(tmp_path)
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    configs = [
        {"label": "Movies", "path": str(media_dir)},
        {"label": "TV Shows", "path": str(media_dir)},
    ]
    errors = state.validate_media_configs(configs)
    assert any("already registered" in err for err in errors)


def test_validate_media_configs_detects_duplicate_names_case_insensitive(tmp_path):
    state = _make_settings_state(tmp_path)
    media_dir1 = tmp_path / "media1"
    media_dir1.mkdir()
    media_dir2 = tmp_path / "media2"
    media_dir2.mkdir()
    configs = [
        {"label": "Movies", "path": str(media_dir1)},
        {"label": "movies", "path": str(media_dir2)},
    ]
    errors = state.validate_media_configs(configs)
    assert any("unique" in err.lower() for err in errors)


def test_validate_media_configs_rejects_invalid_name_characters(tmp_path):
    state = _make_settings_state(tmp_path)
    media_dir = tmp_path / "media"
    media_dir.mkdir()
    configs = [
        {"label": "Path/To/Movies", "path": str(media_dir)},
    ]
    errors = state.validate_media_configs(configs)
    assert any("invalid name" in err.lower() for err in errors)


def test_validate_media_configs_accepts_valid_configs(tmp_path):
    state = _make_settings_state(tmp_path)
    media_dir1 = tmp_path / "media1"
    media_dir1.mkdir()
    media_dir2 = tmp_path / "media2"
    media_dir2.mkdir()
    configs = [
        {"label": "Movies", "path": str(media_dir1)},
        {"label": "TV-Shows", "path": str(media_dir2)},
    ]
    errors = state.validate_media_configs(configs)
    assert errors == []


def test_validate_media_configs_should_preserve_trailing_space_path_names(
    tmp_path, monkeypatch
):
    state = _make_settings_state(tmp_path)
    media_dir = tmp_path / "media "
    monkeypatch.setattr(Path, "is_dir", lambda _path: True)

    errors = state.validate_media_configs([{"label": "Movies", "path": str(media_dir)}])

    assert errors == []


def test_manual_filter_items_should_preserve_trailing_space_paths():
    normalized = DbFilters._normalize_manual_items(
        [
            {
                "media_folder": "/media/films ",
                "media_id": 1,
                "rel_path": "movie /movie.mkv ",
            }
        ]
    )

    assert normalized[0]["media_folder"] == "/media/films "
    assert normalized[0]["rel_path"] == "movie /movie.mkv "


# --- DbFilters validation tests ---


def _make_filter_store(tmp_path: Path) -> DbFilters:
    """Create a DbFilters instance with a temp database."""
    state = MagicMock()
    state.media_configs = []
    return DbFilters(state, db_path=tmp_path / "filter.db")


def test_save_filter_rejects_invalid_name_characters(tmp_path):
    store = _make_filter_store(tmp_path)
    try:
        store.save_filter("Path/To/Filter", [])
        assert False, "Expected ValueError"
    except ValueError as exc:
        assert "Name may only contain" in str(exc)


def test_save_filter_rejects_duplicate_names_case_insensitive(tmp_path):
    store = _make_filter_store(tmp_path)
    store.save_filter("MyFilter", [])
    try:
        store.save_filter("myfilter", [])
        assert False, "Expected ValueError"
    except ValueError as exc:
        assert "already exists" in str(exc)


def test_save_filter_allows_rename_to_same_name_case(tmp_path):
    store = _make_filter_store(tmp_path)
    store.save_filter("MyFilter", [])
    # Renaming to the same name (different case) should work if it's the same filter
    store.save_filter("MyFilter", [], original_name="MyFilter")
    filters = store.list_filters()
    # Just the user filter (no playlist templates in test DB)
    assert len(filters) == 1
    names = {f["name"] for f in filters}
    assert "MyFilter" in names


def test_save_filter_rejects_name_with_quotes(tmp_path):
    store = _make_filter_store(tmp_path)
    try:
        store.save_filter("Filter's", [])
        assert False, "Expected ValueError"
    except ValueError as exc:
        assert "Name may only contain" in str(exc)


def test_save_filter_without_original_name_should_update_existing(tmp_path):
    """Simulates import: saving a filter with an existing name without original_name."""
    store = _make_filter_store(tmp_path)
    store.save_filter("MyFilter", [{"filter": "Folder", "value": "old"}])
    # Import scenario: no original_name provided
    store.save_filter("MyFilter", [{"filter": "Folder", "value": "new"}])
    filters = store.list_filters()
    assert len(filters) == 1
    assert filters[0]["name"] == "MyFilter"
    assert filters[0]["filters"] == [{"filter": "Folder", "value": "new"}]


def test_save_filter_case_insensitive_duplicate_without_original_name(tmp_path):
    """Saving a case variant of an existing filter name should still conflict."""
    store = _make_filter_store(tmp_path)
    store.save_filter("MyFilter", [])
    store.save_filter("OtherFilter", [])
    # "otherfilter" is a case variant of "OtherFilter" — should be rejected
    # since the exact-name lookup finds no match, so old is None
    try:
        store.save_filter("otherfilter", [{"filter": "Tag", "value": "x"}])
        assert False, "Expected ValueError"
    except ValueError as exc:
        assert "already exists" in str(exc)
    filters = store.list_filters()
    assert len(filters) == 2
