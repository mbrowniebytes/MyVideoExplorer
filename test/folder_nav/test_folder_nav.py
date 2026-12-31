from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.folder_filter.folder_filter import FolderFilters
from MyVideoExplorer.folder_filter.folder_filter_engine import FolderFilterEngine
from MyVideoExplorer.folder_nav.folder_nav import FolderNav
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.settings.settings import Settings
from MyVideoExplorer.utils.filesystem.file_util import FileUtil


class TestFolderNav:
    @pytest.fixture
    def folder_nav(self, qtbot):
        # Create real widgets to satisfy PySide6's type checking in layout.addWidget
        # but keep them minimal or stub their logic if needed
        settings = MagicMock(spec=Settings)
        settings.media_configs = []
        settings.saved_filters = {}
        settings.settings_data_model = MagicMock()
        settings.sig_changed = MagicMock()

        file_util = MagicMock(spec=FileUtil)
        engine = MagicMock(spec=FolderFilterEngine)
        mock_log = MagicMock()
        filters = FolderFilters(engine, file_util, settings, mock_log, LangEn())

        widget = FolderNav(filters, mock_log)

        widget.build()
        qtbot.addWidget(widget)
        return widget

    def test_ui_initialization(self, folder_nav):
        """Verify sub-widgets are added to layout."""
        # It has FolderNavFilters and a stretch
        assert folder_nav.layout().count() >= 1
        assert folder_nav.folder_filter_widget.parent() == folder_nav

    def test_set_root_folders(self, folder_nav):
        """Verify root folder is propagated to sub-widgets."""
        test_paths = ["/new/root"]
        folder_nav.set_root_folders(test_paths)
        assert folder_nav.root_folders == test_paths
        assert folder_nav.folder_filter_widget.root_folders == test_paths

    def test_immediate_filter_request_should_cancel_root_refresh_timer(
        self, folder_nav, qtbot
    ):
        callbacks = []
        with (
            patch.object(folder_nav.folder_filter_widget, "build_nav_combo"),
            patch.object(folder_nav.folder_filter_widget, "refresh_media_combo"),
            patch.object(
                folder_nav.folder_filter_widget,
                "apply_filters",
                side_effect=lambda on_complete=None: callbacks.append(on_complete),
            ) as apply_filters,
        ):
            folder_nav.set_root_folders(["/new/root"])
            assert folder_nav._filter_timer.isActive()

            folder_nav.folder_filter_widget.filters_requested.emit()
            assert not folder_nav._filter_timer.isActive()

            # apply_filters fires synchronously on the signal; no wait needed.
            apply_filters.assert_called_once()
            assert len(callbacks) == 1

    def test_stale_filter_completion_should_not_publish_after_newer_request(
        self, folder_nav
    ):
        callbacks = []
        published = []
        folder_nav.filtered_items_updated.connect(published.append)
        with patch.object(
            folder_nav.folder_filter_widget,
            "apply_filters",
            side_effect=lambda on_complete=None: callbacks.append(on_complete),
        ):
            folder_nav.apply_filters()
            folder_nav.apply_filters()

            callbacks[0](["stale"])
            assert published == []
            callbacks[1](["latest"])

        assert len(published) == 1
        assert published[0].data == ["latest"]

    def test_root_change_should_invalidate_pending_filter_completion(
        self, folder_nav, qtbot
    ):
        callbacks = []
        published = []
        folder_nav.filtered_items_updated.connect(published.append)
        with (
            patch.object(folder_nav.folder_filter_widget, "build_nav_combo"),
            patch.object(folder_nav.folder_filter_widget, "refresh_media_combo"),
            patch.object(
                folder_nav.folder_filter_widget,
                "apply_filters",
                side_effect=lambda on_complete=None: callbacks.append(on_complete),
            ),
        ):
            folder_nav.apply_filters()
            folder_nav.set_root_folders(["/new/root"])

            callbacks[0](["old-root-result"])
            assert published == []
            folder_nav.set_root_folders(["/other/root"])
            qtbot.waitUntil(lambda: len(callbacks) == 2)
            callbacks[1](["new-root-result"])

        assert [payload.data for payload in published] == [["new-root-result"]]

    def test_root_controls_refresh_should_emit_success_after_both_combos_refresh(
        self, folder_nav
    ):
        refreshed = []
        folder_nav.root_refresh_succeeded.connect(lambda: refreshed.append(True))
        with (
            patch.object(folder_nav.folder_filter_widget, "build_nav_combo") as build,
            patch.object(
                folder_nav.folder_filter_widget, "refresh_media_combo"
            ) as refresh,
        ):
            folder_nav._refresh_filters()

        build.assert_called_once_with()
        refresh.assert_called_once_with()
        assert refreshed == [True]

    def test_root_controls_refresh_failure_should_emit_recovery_event(self, folder_nav):
        failures = []
        folder_nav.root_refresh_failed.connect(failures.append)
        with patch.object(
            folder_nav.folder_filter_widget,
            "build_nav_combo",
            side_effect=RuntimeError("invalid root"),
        ):
            folder_nav._refresh_filters()

        assert failures == ["build_nav_combo: invalid root"]

    def test_clear_saved_filter_should_issue_only_one_filter_request(self, folder_nav):
        filter_widget = folder_nav.folder_filter_widget
        filter_widget.saved_filters_combo.addItem("Saved filter", "Saved filter")

        with patch.object(filter_widget, "apply_filters") as apply_filters:
            filter_widget.saved_filters_combo.setCurrentIndex(1)
            apply_filters.reset_mock()
            folder_nav.clear_saved_filter()

        apply_filters.assert_called_once()

    @pytest.mark.parametrize(
        "failed_operation", ["build_nav_combo", "refresh_media_combo"]
    )
    def test_root_refresh_failure_should_be_reported_and_allow_recovery(
        self, folder_nav, failed_operation
    ):
        filter_widget = folder_nav.folder_filter_widget
        errors = []
        folder_nav.root_refresh_failed.connect(errors.append)
        with patch.object(
            filter_widget,
            failed_operation,
            side_effect=RuntimeError("refresh failed"),
        ):
            folder_nav.set_root_folders(["/broken/root"])

        assert errors == [f"{failed_operation}: refresh failed"]
        assert not folder_nav._filter_timer.isActive()
        folder_nav.log_util.error.assert_called_once()

        with (
            patch.object(filter_widget, "build_nav_combo"),
            patch.object(filter_widget, "refresh_media_combo"),
        ):
            folder_nav.set_root_folders(["/recovered/root"])

        assert folder_nav._filter_timer.isActive()

    def test_unexpected_root_refresh_error_should_propagate(self, folder_nav):
        with patch.object(
            folder_nav.folder_filter_widget,
            "build_nav_combo",
            side_effect=ValueError("invalid configuration"),
        ):
            with pytest.raises(ValueError, match="invalid configuration"):
                folder_nav.set_root_folders(["/invalid/root"])

        assert not folder_nav._filter_timer.isActive()

    def test_apply_filters_call(self, folder_nav, qtbot):
        """Verify apply_filters_requested propagates items from sub-widget."""
        mock_items = [MagicMock()]

        # Patch the real sub-widget's method to use a callback
        def side_effect(on_complete=None):
            if on_complete:
                on_complete(mock_items)

        with patch.object(
            folder_nav.folder_filter_widget, "apply_filters", side_effect=side_effect
        ) as mock_apply:
            with qtbot.waitSignal(folder_nav.filtered_items_updated) as blocker:
                folder_nav.apply_filters()

            mock_apply.assert_called_once()
            assert blocker.args[0].data == mock_items
            assert blocker.args[0].sender == "FolderNav"
            assert blocker.args[0].flow is SignalFlow.USER_INPUT

    def test_inactive_signals_should_not_be_declared(self):
        assert not hasattr(FolderNav, "selected_folder_changed")
        assert not hasattr(FolderNav, "enqueue_playlist_requested")

    def test_signal_forwarding(self, folder_nav, qtbot):
        """Verify signals from sub-widgets are forwarded."""
        # Test root_folder_changed forwarding (emitted by filters when folder is selected from combo)
        with qtbot.waitSignal(folder_nav.root_folder_changed) as blocker:
            payload = SignalPayload(
                data="/emitted/path",
                sender="Test",
                name="Test",
                description="Test",
                flow=SignalFlow.USER_INPUT,
            )
            folder_nav.folder_filter_widget.root_folder.emit(payload)
        assert blocker.args[0] is payload

        # Test genre_changed forwarding
        with qtbot.waitSignal(folder_nav.genre_changed) as blocker:
            payload = SignalPayload(
                data="Action",
                sender="Test",
                name="Test",
                description="Test",
                flow=SignalFlow.USER_INPUT,
            )
            folder_nav.folder_filter_widget.genre_changed.emit(payload)
        assert blocker.args[0] is payload

    def test_apply_theme(self, folder_nav):
        """Verify theme application calls sub-widgets."""
        with patch.object(
            folder_nav.folder_filter_widget, "apply_theme"
        ) as mock_filter_theme:
            folder_nav.apply_theme()
            assert mock_filter_theme.called
