from __future__ import annotations

from unittest.mock import MagicMock, patch

from MyVideoExplorer.db.db_scan_worker import ScanWorker
from MyVideoExplorer.settings.media.settings_media_folder_browser_section import (
    SettingsMediaFolderBrowserSection,
)
from MyVideoExplorer.settings.settings_media_db import same_media_database_path
from MyVideoExplorer.settings.settings_state import SettingsState


def test_same_media_database_path_should_use_shared_path_identity(tmp_path):
    first = tmp_path / "Movies.db"
    second = tmp_path / "movies.db"
    distinct = tmp_path / "other.db"

    assert same_media_database_path(first, second)
    assert not same_media_database_path(first, distinct)


def test_settings_state_get_db_path(tmp_path):
    mock_log_util = MagicMock()
    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            state = SettingsState(
                mock_log_util, filter_db_path=tmp_path / "filter_catalog.db"
            )
            assert state.get_db_path({"label": "Movies"}) == "db/media_Movies.db"
            assert state.get_db_path({"label": ""}) == "db/media_media.db"
            assert (
                state.get_db_path({"label": "TV Shows"}, "Anime") == "db/media_Anime.db"
            )
            assert state.get_db_path({"label": ".."}) == "db/media_media.db"


def test_get_media_db_filename_matches_state_and_workers():
    from MyVideoExplorer.settings.settings_media_db import get_media_db_filename

    assert get_media_db_filename("Documentaries") == "db/media_Documentaries.db"
    assert get_media_db_filename("") == "db/media_media.db"
    assert get_media_db_filename(None) == "db/media_media.db"
    assert get_media_db_filename("..") == "db/media_media.db"
    assert get_media_db_filename("Sci-Fi / Fantasy") == "db/media_Sci-Fi _ Fantasy.db"


def test_scan_worker_get_db_path():
    mock_file_util = MagicMock()
    mock_nfo_util = MagicMock()

    worker = ScanWorker(
        {"label": "Documentaries", "path": "/path"}, mock_file_util, mock_nfo_util
    )
    assert worker._get_db_path() == "db/media_Documentaries.db"

    worker_empty = ScanWorker(
        {"label": "", "path": "/path"}, mock_file_util, mock_nfo_util
    )
    assert worker_empty._get_db_path() == "db/media_media.db"

    worker_special = ScanWorker(
        {"label": "Sci-Fi / Fantasy", "path": "/path"},
        mock_file_util,
        mock_nfo_util,
    )
    assert worker_special._get_db_path() == "db/media_Sci-Fi _ Fantasy.db"


def test_rename_db_for_media_config(tmp_path, monkeypatch):
    mock_log_util = MagicMock()
    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            state = SettingsState(
                mock_log_util, filter_db_path=tmp_path / "filter_catalog.db"
            )

            # Change working directory or mock get_db_path to tmp_path
            db_dir = tmp_path / "db"
            db_dir.mkdir()
            old_file = db_dir / "media_OldName.db"
            old_file.write_text("db content")

            monkeypatch.chdir(tmp_path)

            config = {
                "label": "NewName",
                "_previous_label": "OldName",
                "path": "/path",
            }
            state.rename_db_for_media_config(config)

            assert not old_file.exists()
            new_file = db_dir / "media_NewName.db"
            assert new_file.exists()
            assert new_file.read_text() == "db content"
            assert config["_previous_label"] == "NewName"


def test_rename_db_for_media_config_should_preserve_existing_target(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            state = SettingsState(
                MagicMock(), filter_db_path=tmp_path / "filter_catalog.db"
            )
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    old_file = db_dir / "media_OldName.db"
    old_file.write_text("old database")
    new_file = db_dir / "media_NewName.db"
    new_file.write_text("existing database")
    config = {"label": "NewName", "_previous_label": "OldName", "path": "/path"}

    try:
        state.rename_db_for_media_config(config)
    except ValueError:
        pass
    else:
        raise AssertionError("An existing media database target must not be replaced")

    assert old_file.read_text() == "old database"
    assert new_file.read_text() == "existing database"
    assert config["_previous_label"] == "OldName"


def test_section_rename_db_file_if_needed(tmp_path, monkeypatch, qtbot):
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    old_file = db_dir / "media_OldSection.db"
    old_file.write_text("section db content")

    monkeypatch.chdir(tmp_path)

    mock_file_util = MagicMock()
    mock_nfo_util = MagicMock()

    config = {
        "label": "NewSection",
        "_previous_label": "OldSection",
        "path": "/path",
    }

    section = SettingsMediaFolderBrowserSection(
        media_config=config,
        get_db_path_callback=lambda c, label_override=None: (
            f"db/media_{label_override or c.get('label')}.db"
        ),
        file_util=mock_file_util,
        nfo_util=mock_nfo_util,
        parent=None,
    )
    qtbot.addWidget(section)

    section._rename_db_file_if_needed(config)

    assert not old_file.exists()
    new_file = db_dir / "media_NewSection.db"
    assert new_file.exists()
    assert new_file.read_text() == "section db content"
    assert config["_previous_label"] == "NewSection"


def test_media_section_required_fields_show_and_clear_outline(qtbot):
    section = SettingsMediaFolderBrowserSection(
        media_config={"label": "Movies", "path": "/movies"},
        get_db_path_callback=lambda config, label_override=None: "db/media.db",
        file_util=MagicMock(),
        nfo_util=MagicMock(),
    )
    qtbot.addWidget(section)

    section.set_required_field_errors(True)
    section.label_edit.clear()
    section.folder_edit.clear()

    assert section.label_edit.property("validation_error") is True
    assert section.folder_edit.property("validation_error") is True

    section.label_edit.setText("Movies")
    assert section.label_edit.property("validation_error") is False
    assert section.folder_edit.property("validation_error") is True

    section.folder_edit.setText("/movies")
    assert section.folder_edit.property("validation_error") is False
    section.set_required_field_errors(False)


def test_section_rename_db_file_should_preserve_existing_target(
    tmp_path, monkeypatch, qtbot
):
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    old_file = db_dir / "media_OldSection.db"
    old_file.write_text("old section database")
    new_file = db_dir / "media_NewSection.db"
    new_file.write_text("existing section database")
    monkeypatch.chdir(tmp_path)
    config = {
        "label": "NewSection",
        "_previous_label": "OldSection",
        "path": "/path",
    }
    with (
        patch(
            "MyVideoExplorer.settings.media.settings_media_folder_browser_section.SettingsMediaStatsWorker",
            return_value=MagicMock(get_stats=MagicMock(return_value=None)),
        ),
        patch(
            "MyVideoExplorer.settings.media.settings_media_folder_browser_section.retain_background_worker"
        ),
    ):
        section = SettingsMediaFolderBrowserSection(
            media_config=config,
            get_db_path_callback=lambda c, label_override=None: (
                f"db/media_{label_override or c.get('label')}.db"
            ),
            file_util=MagicMock(),
            nfo_util=MagicMock(),
        )
    qtbot.addWidget(section)

    try:
        section._rename_db_file_if_needed(config)
    except ValueError:
        pass
    else:
        raise AssertionError("An existing media database target must not be replaced")

    assert old_file.read_text() == "old section database"
    assert new_file.read_text() == "existing section database"
    assert config["_previous_label"] == "OldSection"


def test_sync_db_file_names_should_roll_back_earlier_renames_on_failure(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    with patch("MyVideoExplorer.settings.settings_state.SettingsState._load_settings"):
        with patch(
            "MyVideoExplorer.settings.settings_state.SettingsState._ensure_defaults"
        ):
            state = SettingsState(
                MagicMock(), filter_db_path=tmp_path / "filter_catalog.db"
            )
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    first_old = db_dir / "media_First.db"
    first_old.write_text("first database")
    second_old = db_dir / "media_Second.db"
    second_old.write_text("second database")
    configs = [
        {"label": "NewFirst", "_previous_label": "First", "path": "/first"},
        {"label": "NewSecond", "_previous_label": "Second", "path": "/second"},
    ]
    original_replace = type(first_old).replace

    def fail_second_rename(path, target):
        if path.name == "media_Second.db":
            raise OSError("simulated rename failure")
        return original_replace(path, target)

    monkeypatch.setattr(type(first_old), "replace", fail_second_rename)

    try:
        state.sync_db_file_names(configs)
    except OSError as error:
        assert "simulated rename failure" in str(error)
    else:
        raise AssertionError("The injected rename failure should be raised")

    assert first_old.read_text() == "first database"
    assert second_old.read_text() == "second database"
    assert not (db_dir / "media_NewFirst.db").exists()
    assert not (db_dir / "media_NewSecond.db").exists()
    assert [config["_previous_label"] for config in configs] == ["First", "Second"]
