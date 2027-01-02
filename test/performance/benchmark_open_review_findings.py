from __future__ import annotations

import argparse
import json
import shutil
import statistics
import threading
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import duckdb
from PySide6.QtCore import QEventLoop, QObject, QThreadPool, QTimer, Slot
from PySide6.QtWidgets import QApplication

from MyVideoExplorer.db.db_play_history import DbPlayHistory
from MyVideoExplorer.db.db_tags import DbTags
from MyVideoExplorer.db.filters.db_filters import DbFilters
from MyVideoExplorer.folder_list.folder_list_view import FolderListView
from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.media_nav_search.media_nav_search import MediaNavSearch
from MyVideoExplorer.media_nav_search.media_nav_search_criteria import (
    MediaNavSearchCriteria,
)
from MyVideoExplorer.settings.filters.export_filter_item import ExportFilterItem
from MyVideoExplorer.settings.filters.filter_export_payload import FilterExportPayload
from MyVideoExplorer.settings.filters.filter_import_result import FilterImportResult
from MyVideoExplorer.settings.filters.settings_filter_export_snapshot_worker import (
    SettingsFilterExportSnapshotWorker,
)
from MyVideoExplorer.settings.filters.settings_filter_import_worker import (
    SettingsFilterImportWorker,
)
from MyVideoExplorer.tag_cloud.tag_catalog_controller import TagCatalogController
from MyVideoExplorer.tag_cloud.tag_catalog_result import TagCatalogResult
from MyVideoExplorer.utils.filesystem.file_util import FileUtils
from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.media.ffprobe_util import FfprobeUtil

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class _TagCatalogMeasurementReceiver(QObject):
    def __init__(self, event_loop: QEventLoop) -> None:
        super().__init__()
        self.event_loop = event_loop
        self.result: TagCatalogResult | None = None

    @Slot(object)
    def receive(self, result: TagCatalogResult) -> None:
        self.result = result
        self.event_loop.quit()


class _PerformanceSettings:
    def __init__(self, media_configs: list[dict[str, str]]) -> None:
        self.media_configs = media_configs
        self.tags: list[dict[str, str]] = []

    def db_enabled(self) -> bool:
        return bool(self.media_configs)

    @staticmethod
    def get_db_path(config: dict[str, str]) -> str:
        return config["db_path"]

    def set_tags(self, tags: list[dict[str, str]]) -> None:
        self.tags = tags

    @staticmethod
    def normalize_tags(tags: list[dict[str, str]]) -> list[dict[str, str]]:
        return [dict(tag) for tag in tags]


def _sample(
    operation: Callable[[], Any], *, repetitions: int = 3, track_memory: bool = False
) -> tuple[dict[str, Any], Any]:
    durations_ms: list[float] = []
    peak_bytes: list[int] = []
    result: Any = None
    for _ in range(repetitions):
        if track_memory:
            tracemalloc.start()
        start = time.perf_counter()
        result = operation()
        durations_ms.append((time.perf_counter() - start) * 1000)
        if track_memory:
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            peak_bytes.append(peak)
    measurement: dict[str, Any] = {
        "samples_ms": [round(value, 3) for value in durations_ms],
        "median_ms": round(statistics.median(durations_ms), 3),
    }
    if peak_bytes:
        measurement["median_peak_python_bytes"] = int(statistics.median(peak_bytes))
    return measurement, result


def _seed_media_catalog(media_db: Path) -> int:
    FfprobeUtil("", str(media_db))
    with duckdb.connect(str(media_db)) as connection:
        row = connection.execute("SELECT count(*) FROM media_file").fetchone()
        count = int(row[0]) if row is not None else 0
        connection.execute(
            """
            UPDATE media_file
            SET user_tags = CASE WHEN id % 2 = 0
                THEN ['Performance', 'batch-even']
                ELSE ['Performance', 'batch-odd'] END,
                ffprobe_scanned_at = CURRENT_TIMESTAMP
            """
        )
        connection.execute(
            """
            INSERT INTO media_file_video (id, media_file_id, stream_index)
            SELECT id, id, 0 FROM media_file
            ON CONFLICT DO NOTHING
            """
        )
    return count


def _benchmark_media_catalog(dataset_dir: Path, scratch_dir: Path) -> dict[str, Any]:
    media_db = dataset_dir / "media.db"
    media_root = FileUtils.normalize_path(dataset_dir / "media")
    database_path = FileUtils.normalize_path(media_db)
    if not media_db.is_file():
        raise FileNotFoundError(f"Performance media database not found: {media_db}")

    count = _seed_media_catalog(media_db)
    settings = _PerformanceSettings([{"path": media_root, "db_path": database_path}])
    with duckdb.connect(database_path, read_only=True) as connection:
        row = connection.execute(
            "SELECT file_path FROM media_file ORDER BY file_path LIMIT 1"
        ).fetchone()
    if row is None:
        raise RuntimeError(f"No media rows found in {media_db}")
    selected_file = str(row[0])

    play_history = DbPlayHistory(settings)
    history_read, history_value = _sample(
        lambda: play_history.get_history(selected_file)
    )
    history_write, write_value = _sample(
        lambda: play_history.set_qty_played(selected_file, 3)
    )

    tag_store = DbTags(settings, db_path=scratch_dir / "tag-catalog.db")
    tag_read, selected_tags = _sample(lambda: tag_store.get_tags(selected_file))
    tag_write, tag_write_result = _sample(
        lambda: tag_store.set_tags(selected_file, ["Performance", "batch-even"])
    )
    tag_cold, tag_counts = _sample(tag_store.get_tag_counts)
    tag_warm, _ = _sample(tag_store.get_tag_counts)

    search = MediaNavSearch(settings)
    criteria = MediaNavSearchCriteria(query="")
    broad_search, folder_rows = _sample(
        lambda: search.search(criteria), track_memory=True
    )
    matching_paths, file_paths = _sample(
        lambda: search.matching_file_paths(criteria), track_memory=True
    )

    ffprobe = FfprobeUtil("", database_path)
    ffprobe_stats, stats = _sample(ffprobe.get_stats)
    repeated_stats_calls = 20
    repeated_stats, repeated_stats_results = _sample(
        lambda: [ffprobe.get_stats() for _ in range(repeated_stats_calls)],
        repetitions=1,
    )

    second_db = scratch_dir / "second-media.db"
    shutil.copyfile(media_db, second_db)
    cross_database_settings = _PerformanceSettings(
        [
            {"path": media_root, "db_path": database_path},
            {"path": f"{media_root}/second", "db_path": str(second_db)},
        ]
    )
    cross_db_tags = DbTags(
        cross_database_settings, db_path=scratch_dir / "cross-db-tag-catalog.db"
    )
    cross_db_tags.add_catalog_tag("Performance")
    tag_controller = TagCatalogController(cross_db_tags)
    rename_loop = QEventLoop()
    rename_receiver = _TagCatalogMeasurementReceiver(rename_loop)
    tag_controller.result_ready.connect(rename_receiver.receive)
    rename_started = time.perf_counter()
    tag_controller.rename_tag("Performance", "Performance Renamed", "#808080")
    rename_loop.exec()
    rename_duration_ms = (time.perf_counter() - rename_started) * 1000
    cross_database_rename = {
        "samples_ms": [round(rename_duration_ms, 3)],
        "median_ms": round(rename_duration_ms, 3),
    }
    rename_result = rename_receiver.result
    cross_database, combined_counts = _sample(cross_db_tags.get_tag_counts)

    return {
        "media_rows": count,
        "h08_play_history_read": {
            **history_read,
            "record_found": history_value is not None,
        },
        "h08_play_history_write": {
            **history_write,
            "updated": write_value,
        },
        "h08_media_tag_read": {
            **tag_read,
            "tags_found": len(selected_tags) if selected_tags is not None else None,
        },
        "h08_media_tag_write": {
            **tag_write,
            "updated": tag_write_result,
        },
        "h09_cold_tag_counts": {
            **tag_cold,
            "distinct_tags": len(tag_counts),
            "assignments_counted": sum(tag_counts.values()),
        },
        "h09_cached_tag_counts": tag_warm,
        "h10_broad_search": {
            **broad_search,
            "folders_returned": len(folder_rows),
        },
        "h10_matching_file_paths": {
            **matching_paths,
            "paths_returned": len(file_paths),
        },
        "h15_two_database_tag_counts": {
            **cross_database,
            "distinct_tags": len(combined_counts),
            "assignments_counted": sum(combined_counts.values()),
        },
        "h15_two_database_tag_rename": {
            **cross_database_rename,
            "renamed": rename_result.saved if rename_result is not None else False,
            "media_databases": 2,
            "media_rows_updated": count * 2,
        },
        "h17_ffprobe_stats_refresh": {
            **ffprobe_stats,
            "probed_files": stats.probed_files,
            "video_streams": stats.video_streams,
        },
        "h17_repeated_ffprobe_stats_refresh": {
            **repeated_stats,
            "calls": len(repeated_stats_results),
            "median_ms_per_call": round(
                repeated_stats["median_ms"] / len(repeated_stats_results), 3
            ),
        },
    }


def _benchmark_filter_catalog(
    scratch_dir: Path, *, imported_filters: int, manual_items: int
) -> dict[str, Any]:
    filter_store = DbFilters(
        SimpleNamespace(media_configs=[]), scratch_dir / "filters.db"
    )
    payload = FilterExportPayload(
        app_version="performance-fixture",
        groups=[],
        filters=[
            ExportFilterItem(
                name=f"Performance Filter {index:05d}",
                filters=[],
                sort_option="default",
            )
            for index in range(imported_filters)
        ],
    )
    import_measurement, import_result = _sample(
        lambda: _run_filter_import_worker(filter_store, payload),
        repetitions=1,
    )

    filter_store.save_filter(
        "Performance Manual List",
        [],
        sort_option="manual",
        manual_items=[
            {
                "media_folder": f"/performance/movie-{index:05d}",
                "media_id": index + 1,
                "rel_path": "movie.mp4",
            }
            for index in range(manual_items)
        ],
    )
    export_measurement, export_data = _sample(
        lambda: _run_filter_export_snapshot_worker(filter_store),
        repetitions=1,
    )
    exported_manual_items = len(export_data["filters"][-1].get("manual_items", []))
    return {
        "h13_import_persistence": {
            **import_measurement,
            "filters_imported": import_result.imported_filters,
            "failures": len(import_result.failures),
            "filter_count": imported_filters,
        },
        "h14_export_snapshot": {
            **export_measurement,
            "filters_exported": len(export_data["filters"]),
            "manual_items_exported": exported_manual_items,
        },
    }


def _run_filter_import_worker(
    filter_store: DbFilters, payload: FilterExportPayload
) -> FilterImportResult:
    worker = SettingsFilterImportWorker(filter_store, payload)
    worker.start()
    if not worker.wait(120_000):
        worker.requestInterruption()
        worker.wait(5000)
        raise TimeoutError("Filter import worker did not finish")
    if worker.result is None:
        raise RuntimeError("Filter import worker finished without a result")
    return worker.result


def _run_filter_export_snapshot_worker(filter_store: DbFilters) -> dict[str, Any]:
    worker = SettingsFilterExportSnapshotWorker(filter_store)
    worker.start()
    if not worker.wait(120_000):
        worker.requestInterruption()
        worker.wait(5000)
        raise TimeoutError("Filter export snapshot worker did not finish")
    if worker.payload is None:
        raise RuntimeError("Filter export snapshot finished without a payload")
    return worker.payload


def _probe_accessibility_refreshes(refreshes: int = 50) -> dict[str, Any]:
    app = QApplication.instance() or QApplication([])
    pool = QThreadPool.globalInstance()
    original_thread_count = pool.maxThreadCount()
    pool.setMaxThreadCount(1)
    release_workers = threading.Event()
    first_worker_started = threading.Event()
    checker_lock = threading.Lock()
    checker_calls = 0
    heartbeat: list[int] = []
    view = FolderListView(log_util=MagicMock(), lang=LangEn())
    folder = FileUtilModel(type="dir", name="Slow root", full_path="/slow-root")

    def slow_check(_path: str) -> bool:
        nonlocal checker_calls
        with checker_lock:
            checker_calls += 1
            check_number = checker_calls
        if check_number == 1:
            first_worker_started.set()
            release_workers.wait(timeout=30)
        return check_number == min(refreshes, 2)

    try:
        with patch.object(FileUtils, "is_dir_accessible", side_effect=slow_check):
            view.populate_view([folder])
            if not first_worker_started.wait(timeout=5):
                raise TimeoutError("Accessibility worker did not start")
            for _ in range(1, refreshes):
                view.populate_view([folder])

            heartbeat_timer = QTimer()
            heartbeat_timer.timeout.connect(lambda: heartbeat.append(1))
            heartbeat_timer.start(5)
            event_loop = QEventLoop()
            QTimer.singleShot(150, event_loop.quit)
            event_loop.exec()
            heartbeat_timer.stop()

            retained_during_refresh = len(view._accessibility_workers)
            release_workers.set()
            completion_deadline = time.monotonic() + 10
            while (
                view._accessibility_workers and time.monotonic() < completion_deadline
            ):
                app.processEvents()
                pool.waitForDone(10)
            if view._accessibility_workers:
                raise TimeoutError("Accessibility workers did not finish")
            app.processEvents()
            final_item = view.item(0)
            return {
                "refreshes": refreshes,
                "retained_workers_while_blocked": retained_during_refresh,
                "pool_threads_while_blocked": 1,
                "gui_heartbeat_ticks_150ms": len(heartbeat),
                "checker_calls": checker_calls,
                "final_item_tooltip": final_item.toolTip() if final_item else None,
                "remaining_worker_references": len(view._accessibility_workers),
            }
    finally:
        release_workers.set()
        pool.waitForDone(10000)
        app.processEvents()
        view.close()
        pool.setMaxThreadCount(original_thread_count)


def _positive_int(value: str) -> int:
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("count must be greater than zero")
    return count


def main() -> None:
    application = QApplication.instance() or QApplication([])
    parser = argparse.ArgumentParser(
        description="Profile open review hypotheses against ignored DuckDB fixtures."
    )
    parser.add_argument(
        "--counts",
        nargs="+",
        type=_positive_int,
        default=[1000, 10000],
        help="generated dataset sizes to profile (default: 1000 10000)",
    )
    parser.add_argument(
        "--filter-count",
        type=_positive_int,
        default=100,
        help="filters to apply through the settings import callback",
    )
    parser.add_argument(
        "--manual-items",
        type=_positive_int,
        default=1000,
        help="manual-list rows included in the export snapshot",
    )
    parser.add_argument(
        "--accessibility-refreshes",
        type=_positive_int,
        default=50,
        help="rapid folder-list refreshes in the delayed-worker probe",
    )
    parser.add_argument(
        "--dataset-root",
        type=Path,
        default=_PROJECT_ROOT / "tmp" / "performance",
    )
    args = parser.parse_args()

    report: dict[str, Any] = {
        "fixture_note": (
            "Synthetic generated catalogs; empty media placeholders; warm-process "
            "timings are not representative-library guarantees."
        ),
        "datasets": {},
    }
    for count in args.counts:
        dataset_dir = args.dataset_root / f"review-hypotheses-{count // 1000}k"
        if count % 1000 or not dataset_dir.is_dir():
            raise FileNotFoundError(
                f"Expected generated {count}-row dataset at {dataset_dir}"
            )
        with TemporaryDirectory(
            prefix=f"review-hypotheses-{count}-", dir=args.dataset_root
        ) as scratch:
            scratch_dir = Path(scratch)
            report["datasets"][str(count)] = {
                **_benchmark_media_catalog(dataset_dir, scratch_dir),
                **_benchmark_filter_catalog(
                    scratch_dir,
                    imported_filters=args.filter_count,
                    manual_items=args.manual_items,
                ),
            }
    report["h18_accessibility_refresh_probe"] = _probe_accessibility_refreshes(
        args.accessibility_refreshes
    )
    application.processEvents()
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
