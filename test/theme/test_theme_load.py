from __future__ import annotations

import logging
import shutil
from contextlib import contextmanager
from copy import deepcopy
from functools import partial

import pytest
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QComboBox, QMainWindow, QTabWidget

from MyVideoExplorer.app import app_container
from MyVideoExplorer.app.app import App
from MyVideoExplorer.app.app_container import AppContainer
from MyVideoExplorer.db.db_migrations import DbMigrations
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.settings import settings_state
from MyVideoExplorer.settings.filters import settings_filter_import
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.settings.settings_app_tab import SettingsAppTab
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging import log_util
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.font_util import FontUtil


@contextmanager
def isolated_startup(tmp_path, app):
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    defaults = sandbox / "defaults"
    shutil.copytree(settings_state.PACKAGE_CFG_DIR, defaults)
    (sandbox / "cfg").mkdir()
    (sandbox / "cfg" / "settings_ui.json").write_text(
        '{"font_size": 23, "app_font": "Lato", "indent_indicator": "."}',
        encoding="utf-8",
    )
    (sandbox / "cfg" / "settings_media.json").write_text(
        '{"media_configs": [], "db_enabled": false}', encoding="utf-8"
    )
    (sandbox / "cfg" / "settings_state.json").write_text("{}", encoding="utf-8")

    font = QFont(app.font())
    stylesheet = app.styleSheet()
    root_logger = logging.getLogger()
    asyncio_logger = logging.getLogger("asyncio")
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(sandbox)
        patch.setattr(settings_state, "PACKAGE_CFG_DIR", defaults)
        for name in ("STATE", "APP", "PLAYER", "UI", "MEDIA", "FILTER"):
            patch.setattr(
                settings_state,
                f"DEFAULTS_{name}_FILE",
                defaults / f"defaults_{name.lower()}.json",
            )
        patch.setattr(
            app_container, "DEFAULTS_APP_FILE", defaults / "defaults_app.json"
        )
        patch.setattr(settings_filter_import, "PACKAGE_CFG_DIR", defaults)
        patch.setattr(
            settings_filter_import,
            "PLAYLISTS_FILE",
            defaults / "filters_playlists.json",
        )
        patch.setattr(
            settings_state,
            "DEFAULT_FILTER_DB_PATH",
            sandbox / "db" / "filter_catalog.db",
        )
        patch.setattr(
            app_container,
            "DbTags",
            partial(DbTags, db_path=sandbox / "db" / "tag_catalog.db"),
        )
        patch.setattr(DbMigrations, "_migration_locks", {})
        patch.setattr(APP_THEME, "config", deepcopy(APP_THEME.config))
        patch.setattr(APP_THEME, "app", APP_THEME.app)
        patch.setattr(APP_THEME, "_refreshed_widgets", set())
        patch.setattr(APP_THEME, "_refreshing", APP_THEME._refreshing)
        patch.setattr(APP_THEME, "_current_hook_widget", APP_THEME._current_hook_widget)
        patch.setattr(APP_THEME, "_last_font_size", APP_THEME._last_font_size)
        patch.setattr(
            APP_THEME, "_inherited_default_font", APP_THEME._inherited_default_font
        )
        patch.setattr(FontUtil, "load_custom_fonts", lambda self: None)
        patch.setattr(LogUtil, "_default_instance", None)
        patch.setattr(log_util, "LOG_DIR", sandbox / "log")
        patch.setattr(LogUtil, "LOG_FILE", sandbox / "log" / "app.log")
        patch.setattr(root_logger, "handlers", [])
        patch.setattr(root_logger, "level", root_logger.level)
        patch.setattr(asyncio_logger, "level", asyncio_logger.level)
        try:
            yield sandbox
        finally:
            app.setFont(font)
            app.setStyleSheet(stylesheet)
            for handler in root_logger.handlers[:]:
                root_logger.removeHandler(handler)
                handler.close()


class TestThemeOnLoad:
    def test_theme_applied_after_build(self, qtbot, tmp_path, monkeypatch):
        project = tmp_path / "project"
        (project / "cfg").mkdir(parents=True)
        (project / "db").mkdir()
        sentinels = {
            project / "cfg" / "settings_app.json": b'{"log_level": "debug"}',
            project / "cfg" / "settings_ui.json": b'{"font_size": 7}',
            project / "db" / "filter_catalog.db": b"filter catalog sentinel",
            project / "db" / "tag_catalog.db": b"tag catalog sentinel",
        }
        for path, contents in sentinels.items():
            path.write_bytes(contents)
        monkeypatch.chdir(project)

        app_instance = QApplication.instance()
        assert isinstance(app_instance, QApplication)
        original_font = QFont(app_instance.font())
        original_stylesheet = app_instance.styleSheet()
        original_config = APP_THEME.config
        original_config_values = deepcopy(original_config)
        original_app = APP_THEME.app
        original_logger = LogUtil._default_instance
        root_logger = logging.getLogger()
        original_handlers = root_logger.handlers
        original_level = root_logger.level
        original_asyncio_level = logging.getLogger("asyncio").level
        original_migration_locks = DbMigrations._migration_locks
        original_migration_lock_values = original_migration_locks.copy()

        with isolated_startup(tmp_path, app_instance) as sandbox:
            window = QMainWindow()
            qtbot.addWidget(window)
            try:
                container = AppContainer(window)
                assert (
                    container.settings.settings_data_model.filter_store.db_path.resolve()
                    == sandbox / "db" / "filter_catalog.db"
                )
                assert (
                    container.db_tags.db_path.resolve()
                    == sandbox / "db" / "tag_catalog.db"
                )
                app = App(app_instance, container, window)
                window.setCentralWidget(app.build())
                assert APP_THEME.font_size == 23

                settings = window.findChild(Settings)
                assert settings is not None
                tabs = settings.findChild(QTabWidget)
                assert tabs is not None
                assert APP_THEME.config.color_surface_primary in tabs.styleSheet()

                app_tab = settings.findChild(SettingsAppTab)
                assert app_tab is not None
                combo = app_tab.findChild(QComboBox)
                assert combo is not None
                assert APP_THEME.config.color_surface_primary in combo.styleSheet()
                assert (
                    combo.font().pointSize() == APP_THEME.font_size
                    or combo.font().pixelSize() == APP_THEME.font_size
                )
            finally:
                window.close()

        assert all(
            path.read_bytes() == contents for path, contents in sentinels.items()
        )
        assert app_instance.font() == original_font
        assert app_instance.styleSheet() == original_stylesheet
        assert APP_THEME.config is original_config
        assert APP_THEME.config == original_config_values
        assert APP_THEME.app is original_app
        assert LogUtil._default_instance is original_logger
        assert root_logger.handlers is original_handlers
        assert root_logger.level == original_level
        assert logging.getLogger("asyncio").level == original_asyncio_level
        assert DbMigrations._migration_locks is original_migration_locks
        assert DbMigrations._migration_locks == original_migration_lock_values
