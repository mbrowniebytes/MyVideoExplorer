from __future__ import annotations

import shutil

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QMainWindow

from MyVideoExplorer.app.app_controller import AppController
from MyVideoExplorer.app.app_interaction_handler import AppInteractionHandler
from MyVideoExplorer.app.app_signal_wiring import AppSignalWiring
from MyVideoExplorer.app.app_signals import SignalRegistry
from MyVideoExplorer.app.window_placement import WindowPlacement
from MyVideoExplorer.app_operations.app_operation_coordinator import (
    AppOperationCoordinator,
)
from MyVideoExplorer.compare.compare_db_import_worker import (
    cancel_active_compare_db_import_workers,
)
from MyVideoExplorer.compare.compare_worker import cancel_active_compare_workers
from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.media_database_service import MediaDatabaseService
from MyVideoExplorer.file_list.file_list import FileList
from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.folder_list.folder_list import FolderList
from MyVideoExplorer.folder_nav.folder_nav import FolderNav
from MyVideoExplorer.image_list.image_list import ImageList
from MyVideoExplorer.image_list.image_list_view import ImageListView
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_info.media_info import MediaInfo
from MyVideoExplorer.media_info.media_info_view import MediaInfoView
from MyVideoExplorer.media_info_side.media_info_side_view import MediaInfoSideView
from MyVideoExplorer.media_info_tabs.media_info_tabs import MediaInfoTabs
from MyVideoExplorer.media_nav_search.media_nav_search import MediaNavSearch
from MyVideoExplorer.reports.report_media_compare_worker import (
    cancel_active_media_compare_reports,
)
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.settings.settings_state import DEFAULTS_APP_FILE, SETTINGS_APP_FILE
from MyVideoExplorer.settings.settings_worker_lifecycle import (
    interrupt_background_workers,
)
from MyVideoExplorer.utils.filesystem.file_util import FileUtil, FileUtils
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil
from MyVideoExplorer.utils.serialization.json_util import JsonUtil
from MyVideoExplorer.utils.text.str_util import StrUtil
from MyVideoExplorer.utils.ui.font_util import FontUtil
from MyVideoExplorer.video_player.video_player import VideoPlayer


class AppContainer:
    """
    Composition root: instantiates all components and wires signals.
    Separates CONSTRUCTION from LAYOUT (which stays in App.build()).
    """

    def __init__(self, window: QMainWindow) -> None:
        self._closed = False
        try:
            self._initialize(window)
        except Exception as error:
            try:
                self.close()
            except Exception as cleanup_error:  # noqa: BLE001
                error.add_note(
                    f"Cleanup after container initialization failed: {cleanup_error}"
                )
            log_util = getattr(self, "log_util", None)
            if log_util is not None:
                try:
                    log_util.close()
                except Exception as cleanup_error:  # noqa: BLE001 - cleanup guard
                    error.add_note(
                        f"Closing startup logger after initialization failed: {cleanup_error}"
                    )
            raise

    def _initialize(self, window: QMainWindow) -> None:
        self.window = window
        self._initialize_runtime_services()
        self._initialize_feature_components(window)

    def _initialize_runtime_services(self) -> None:
        # Load saved log level using the shared startup logger instance.
        log_util = LogUtil.get_default().configure("error")
        self.log_util = log_util  # Set early so available even if initialization fails
        self.window_placement = WindowPlacement(
            settings_data_model_getter=lambda: self.settings.settings_data_model,
            log_util=log_util,
        )

        try:
            json_util = JsonUtil(log_util)
            if not SETTINGS_APP_FILE.exists() and DEFAULTS_APP_FILE.exists():
                try:
                    SETTINGS_APP_FILE.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(DEFAULTS_APP_FILE, SETTINGS_APP_FILE)
                except OSError as e:
                    self.log_util.error(
                        f"Failed to create {SETTINGS_APP_FILE} from {DEFAULTS_APP_FILE}: {e}"
                    )
            app_data = json_util.load_json(DEFAULTS_APP_FILE)
            if SETTINGS_APP_FILE.exists():
                app_data.update(json_util.load_json(SETTINGS_APP_FILE))
            log_level = app_data.get("log_level", "error")

            self.log_util = log_util.configure(log_level)
            self.log_util.log_memory("Application starting...")
        except Exception as e:
            self.log_util.error(f"Error loading configuration: {e}")
            raise

        try:
            self.path_utils = FileUtils()
            self.file_util = FileUtil(self.log_util, self.path_utils)
            self.db_service = MediaDatabaseService(self.path_utils)
            self.lang = LangEn()
            self.settings = Settings(
                self.log_util,
                self.file_util,
                self.lang,
                db_service=self.db_service,
            )
        except Exception as e:
            self.log_util.error(f"Error initializing Settings: {e}")
            raise

    def _initialize_feature_components(self, window: QMainWindow) -> None:
        try:
            self.json_util = JsonUtil(self.log_util)
            self.nfo_parse_util = NfoParseUtil(self.file_util, self.log_util)
            self.str_util = StrUtil(self.log_util)
            self.font_util = FontUtil(self.log_util, self.file_util)
            self.db_play_history = DbPlayHistory(
                self.settings.settings_data_model,
                self.path_utils,
                db_service=self.db_service,
            )
            self.db_tags = DbTags(
                self.settings.settings_data_model,
                path_utils=self.path_utils,
                db_service=self.db_service,
            )
            self.settings.tag_store = self.db_tags

            self.signals = SignalRegistry()
            self.controller = AppController(self.log_util, self.signals)

            self.folder_nav_filters_filter = FolderFilterEngine(
                self.nfo_parse_util,
                self.settings.settings_data_model,
                self.log_util,
                self.path_utils,
                db_service=self.db_service,
            )
            self.media_nav_search_service = MediaNavSearch(
                self.settings.settings_data_model,
                self.path_utils,
                db_service=self.db_service,
            )
            self.folder_list = FolderList(
                self.file_util, self.settings, self.log_util, self.lang
            )
            self.folder_list.setParent(self.window)

            self.folder_nav_filters = FolderFilters(
                self.folder_nav_filters_filter,
                self.file_util,
                self.settings,
                self.log_util,
                self.lang,
            )
            self.folder_nav_filters.setParent(self.window)
            self.folder_nav = FolderNav(self.folder_nav_filters, self.log_util)
            self.folder_nav.setParent(self.window)
            self.file_list = FileList(self.file_util, self.log_util, self.lang)
            self.file_list.setParent(self.window)

            self.media_info_view = MediaInfoView(
                self.nfo_parse_util, self.str_util, self.log_util, self.lang
            )
            self.media_info_view.setParent(self.window)
            self.media_info_side_view = MediaInfoSideView(
                self.nfo_parse_util,
                self.str_util,
                self.log_util,
                play_history=self.db_play_history,
                tag_store=self.db_tags,
                tag_state=self.settings.settings_data_model,
                settings_state=self.settings.settings_data_model,
                lang=self.lang,
            )
            self.media_info_side_view.setParent(self.window)
            self.media_info = MediaInfo(
                self.media_info_view, self.media_info_side_view, self.log_util
            )
            self.media_info.setParent(self.window)

            self.image_list_view = ImageListView(
                self.str_util,
                self.media_info_side_view,
                self.file_list,
                self.log_util,
                self.lang,
            )
            self.image_list_view.setParent(self.window)
            self.image_list = ImageList(
                self.file_util,
                self.settings,
                self.nfo_parse_util,
                self.str_util,
                self.image_list_view,
                self.file_list,
                self.log_util,
                self.lang,
            )
            self.image_list.setParent(self.window)

            self.video_player = VideoPlayer(self.file_util, self.log_util)

            self.media_info_tabs = MediaInfoTabs(
                self.log_util,
                media_info=self.media_info,
                image_list=self.image_list,
                settings=self.settings,
                lang=self.lang,
            )
            self.media_info_tabs.setParent(self.window)

            self.interaction_handler = AppInteractionHandler(
                controller=self.controller,
                db_play_history=self.db_play_history,
                file_list=self.file_list,
                folder_list=self.folder_list,
                folder_nav=self.folder_nav,
                folder_nav_filters=self.folder_nav_filters,
                image_list=self.image_list,
                log_util=self.log_util,
                media_info=self.media_info,
                media_info_side_view=self.media_info_side_view,
                media_info_tabs=self.media_info_tabs,
                media_nav_search_service=self.media_nav_search_service,
                settings=self.settings,
                video_player=self.video_player,
            )
            self.operation_coordinator = AppOperationCoordinator(
                on_search_started=self.interaction_handler.on_media_nav_search_started,
                on_search_result=self.interaction_handler.on_media_nav_search_result,
                on_search_error=self.interaction_handler.on_media_nav_search_error,
                on_playlist_result=self.interaction_handler.on_filtered_playlist_result,
                on_playlist_error=self.interaction_handler.on_filtered_playlist_error,
                log_error=self.log_util.error,
                parent=self.window,
            )
            self.interaction_handler.set_operation_coordinator(
                self.operation_coordinator
            )
            self.signal_wiring = AppSignalWiring(
                controller=self.controller,
                file_list=self.file_list,
                folder_list=self.folder_list,
                folder_nav=self.folder_nav,
                folder_nav_filters=self.folder_nav_filters,
                image_list=self.image_list,
                image_list_view=self.image_list_view,
                interaction_handler=self.interaction_handler,
                media_info=self.media_info,
                media_info_side_view=self.media_info_side_view,
                media_info_tabs=self.media_info_tabs,
                resize_window=lambda *args, **kwargs: self.resize_window(
                    self.window, *args, **kwargs
                ),
                settings=self.settings,
                signals=self.signals,
                video_player=self.video_player,
            )
            self.signal_wiring.wire_all_signals()
            application = QCoreApplication.instance()
            if application is not None:
                application.aboutToQuit.connect(self.close_operation_workers)
                application.aboutToQuit.connect(
                    self.close_folder_list_accessibility_checks
                )
                application.aboutToQuit.connect(self.close_file_list_workers)
                application.aboutToQuit.connect(self.close_media_info_workers)
                application.aboutToQuit.connect(self.close_scan_workers)
                application.aboutToQuit.connect(self.close_compare_workers)
                application.aboutToQuit.connect(self.close_report_workers)
                application.aboutToQuit.connect(self.video_player.shutdown)

            # Apply saved launch size and position immediately so the app opens
            # using the user's preferred settings (if present).
            try:
                self.resize_window(
                    self.window,
                    app_size=self.settings.settings_data_model.launch_app_size,
                    app_pos=self.settings.settings_data_model.launch_app_pos,
                    apply_resize=True,
                )
            except Exception as e:  # noqa: BLE001 - cosmetic, non-fatal
                self.log_util.debug(f"Failed applying initial window size/pos: {e}")
        except Exception as e:
            self.log_util.error(
                f"Error during component initialization: {e}",
                extra_info={"component_error": str(e)},
            )
            raise

    def close_operation_workers(self) -> None:
        coordinator = getattr(self, "operation_coordinator", None)
        if coordinator is not None:
            coordinator.shutdown()

    def close_scan_workers(self) -> None:
        """Stop background filesystem scans before releasing the UI."""
        file_util = getattr(self, "file_util", None)
        if file_util is not None:
            overdue = file_util.close()
            if overdue:
                raise RuntimeError(
                    f"{len(overdue)} filesystem task(s) exceeded shutdown timeout"
                )

    def close_file_list_workers(self) -> None:
        """Stop file-list enumeration before closing the filesystem service."""
        file_list = getattr(self, "file_list", None)
        if file_list is not None and not file_list.shutdown():
            raise RuntimeError("File-list worker exceeded shutdown timeout")

    def close(self) -> None:
        """Close resources created by the container once, including partial setup."""
        if self._closed:
            return
        self._closed = True
        errors: list[Exception] = []
        close_actions = [
            self.close_folder_list_accessibility_checks,
            self.close_file_list_workers,
            self.close_media_info_workers,
            self.close_scan_workers,
            self.close_filter_query_worker,
            self.close_operation_workers,
            self.close_compare_workers,
            self.close_report_workers,
            self.close_settings_workers,
            self.close_image_workers,
        ]
        video_player = getattr(self, "video_player", None)
        if video_player is not None:
            close_actions.append(video_player.shutdown)

        for close_action in close_actions:
            try:
                close_action()
            except Exception as error:  # noqa: BLE001 - quit-path error collection
                errors.append(error)
        if errors:
            raise ExceptionGroup("Failed to close app container resources", errors)

    def close_folder_list_accessibility_checks(self) -> None:
        """Stop scoped folder-list accessibility checks before app shutdown."""
        folder_list = getattr(self, "folder_list", None)
        if folder_list is not None and not folder_list.close_accessibility_checks():
            raise RuntimeError(
                "Folder-list accessibility checks exceeded shutdown timeout"
            )

    def close_media_info_workers(self) -> None:
        """Stop retained NFO parsing workers before closing filesystem services."""
        media_info = getattr(self, "media_info", None)
        if media_info is not None and not media_info.shutdown_nfo_workers():
            raise RuntimeError("NFO parse worker exceeded shutdown timeout")

    def close_filter_query_worker(self) -> None:
        """Stop an active folder-filter query before releasing the application UI."""
        filters = getattr(self, "folder_nav_filters", None)
        if filters is not None:
            filters.cancel_active_filter_query()

    def close_settings_workers(self) -> None:
        """Cancel retained settings workers before releasing application resources."""
        overdue = interrupt_background_workers()
        if overdue:
            raise RuntimeError(
                f"{len(overdue)} settings worker(s) exceeded shutdown timeout"
            )

    def close_image_workers(self) -> None:
        """Cancel retained image workers and report overdue shutdown."""
        image_list = getattr(self, "image_list", None)
        if image_list is not None:
            overdue = image_list.close_image_scans()
            if isinstance(overdue, tuple) and overdue:
                raise RuntimeError(
                    f"{len(overdue)} image worker(s) exceeded shutdown timeout"
                )

    def close_report_workers(self) -> None:
        """Cancel retained report exports before releasing application resources."""
        overdue = cancel_active_media_compare_reports()
        if overdue:
            raise RuntimeError(
                f"{len(overdue)} report worker(s) exceeded shutdown timeout"
            )

    def close_compare_workers(self) -> None:
        """Cancel and drain retained comparison and import workers on shutdown."""
        overdue = cancel_active_compare_workers()
        import_overdue = cancel_active_compare_db_import_workers()
        if overdue:
            raise RuntimeError(
                f"{len(overdue)} comparison worker(s) exceeded shutdown timeout"
            )
        if import_overdue:
            raise RuntimeError(
                f"{len(import_overdue)} comparison import worker(s) "
                "exceeded shutdown timeout"
            )

    def resize_window(
        self,
        window: QMainWindow | None,
        app_size: str = "",
        app_pos: str = "",
        apply_resize: bool = True,
    ) -> None:
        """Thin delegation to the WindowPlacement collaborator."""
        self.window_placement.resize_window(
            window, app_size=app_size, app_pos=app_pos, apply_resize=apply_resize
        )
