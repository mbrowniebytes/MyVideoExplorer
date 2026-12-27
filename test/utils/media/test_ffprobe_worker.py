from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import duckdb
import pytest
from PySide6.QtCore import Qt

from MyVideoExplorer.utils.media import ffprobe_worker as ffprobe_worker_module
from MyVideoExplorer.utils.media.ffprobe_util import FfprobeUtil
from MyVideoExplorer.utils.media.ffprobe_worker import FfprobeWorker


class _TrackingFfprobeWorker(FfprobeWorker):
    db_path: str
    run_returned: bool

    def _get_db_path(self) -> str:
        return self.db_path

    def run(self) -> None:
        super().run()
        self.run_returned = True


def test_worker_finished_signal_fires_after_run_returns(qtbot, tmp_path):
    worker = _TrackingFfprobeWorker(
        ffmpeg_folder=str(tmp_path),
        media_config={"label": "Empty"},
        scan_new_only=False,
        file_util=MagicMock(),
    )
    worker.db_path = str(tmp_path / "media.db")
    worker.run_returned = False
    completion_state: list[bool] = []
    worker.finished.connect(
        lambda: completion_state.append(worker.run_returned),
        Qt.ConnectionType.DirectConnection,
    )

    with qtbot.waitSignal(worker.finished, timeout=5000):
        worker.start()

    worker.wait()

    assert completion_state == [True]
    assert not worker.isRunning()


def test_worker_cancellation_should_finish_once_without_probe_summary(qtbot, tmp_path):
    db_path = tmp_path / "media.db"
    file_path = tmp_path / "movie.mkv"
    file_path.touch()
    FfprobeUtil(str(tmp_path), str(db_path))
    with duckdb.connect(str(db_path)) as con:
        con.execute(
            "INSERT INTO media_file (id, file_path) VALUES (1, ?)",
            (file_path.as_posix(),),
        )

    class _CancellingWorker(_TrackingFfprobeWorker):
        def isInterruptionRequested(self) -> bool:
            return True

    worker = _CancellingWorker(
        ffmpeg_folder=str(tmp_path),
        media_config={"label": "Movies"},
        scan_new_only=False,
        file_util=MagicMock(),
    )
    worker.db_path = str(db_path)
    worker.run_returned = False
    completion_state = []
    stages = []
    summaries = []
    worker.finished.connect(
        lambda: completion_state.append(worker.run_returned),
        Qt.ConnectionType.DirectConnection,
    )
    worker.progress_stage.connect(stages.append)
    worker.scan_summary.connect(lambda *summary: summaries.append(summary))

    with qtbot.waitSignal(worker.finished, timeout=5000):
        worker.start()

    worker.wait()

    assert completion_state == [True]
    assert "Scan cancelled" in stages
    assert summaries == []


def test_worker_interruption_during_probe_should_not_report_file_failure(
    tmp_path, monkeypatch
):
    db_path = tmp_path / "media.db"
    file_path = tmp_path / "movie.mkv"
    file_path.touch()
    FfprobeUtil(str(tmp_path), str(db_path))
    with duckdb.connect(str(db_path)) as con:
        con.execute(
            "INSERT INTO media_file (id, file_path) VALUES (1, ?)",
            (file_path.as_posix(),),
        )

    class _CancellableWorker(FfprobeWorker):
        cancellation_requested = False

        def isInterruptionRequested(self) -> bool:
            return self.cancellation_requested

    worker = _CancellableWorker(
        ffmpeg_folder=str(tmp_path),
        media_config={"label": "Movies"},
        scan_new_only=False,
        file_util=MagicMock(),
    )
    worker._get_db_path = lambda: str(db_path)
    summaries = []
    errors = []
    stages = []

    class _InterruptingProbeUtil:
        def __init__(self, _ffmpeg_folder, _db_path):
            self.ffprobe_path = "mock-ffprobe"

        def probe_file(self, _file_path, should_cancel=None):
            worker.cancellation_requested = True
            assert should_cancel is not None and should_cancel()

    monkeypatch.setattr(
        "MyVideoExplorer.utils.media.ffprobe_worker.FfprobeUtil", _InterruptingProbeUtil
    )
    worker.scan_summary.connect(lambda *summary: summaries.append(summary))
    worker.error.connect(errors.append)
    worker.progress_stage.connect(stages.append)

    worker.run()

    assert summaries == []
    assert errors == []
    assert "Scan cancelled" in stages


def _create_stats_worker(tmp_path, count, fake_util, monkeypatch, worker_type=None):
    db_path = tmp_path / "media.db"
    paths = []
    for index in range(count):
        path = tmp_path / f"movie-{index}.mkv"
        path.touch()
        paths.append(path)
    FfprobeUtil(str(tmp_path), str(db_path))
    with duckdb.connect(str(db_path)) as con:
        con.executemany(
            "INSERT INTO media_file (id, file_path) VALUES (?, ?)",
            [(index + 1, path.as_posix()) for index, path in enumerate(paths)],
        )
    monkeypatch.setattr(ffprobe_worker_module, "FfprobeUtil", lambda *_args: fake_util)
    worker_class = worker_type or FfprobeWorker
    worker = worker_class(
        ffmpeg_folder=str(tmp_path),
        media_config={"label": "Movies"},
        scan_new_only=False,
        file_util=MagicMock(),
    )
    worker._get_db_path = lambda: str(db_path)
    return worker


def test_worker_updates_stats_for_each_successful_probe(tmp_path, monkeypatch):
    class _StatsStore:
        ffprobe_path = "mock-ffprobe"

        def __init__(self):
            self.saved_ids = []

        @staticmethod
        def probe_file(_path, _should_cancel=None):
            return {"streams": [{"index": 0, "codec_type": "video"}], "format": {}}

        def save_probe_result(self, file_id, _data):
            self.saved_ids.append(file_id)

    util = _StatsStore()
    worker = _create_stats_worker(tmp_path, 105, util, monkeypatch)
    stats_updates = []
    summaries = []
    worker.stats_updated.connect(lambda _label, stats: stats_updates.append(stats))
    worker.scan_summary.connect(lambda *summary: summaries.append(summary))

    worker.run()

    assert [stats.probed_files for stats in stats_updates] == list(range(1, 106))
    assert [stats.video_streams for stats in stats_updates] == list(range(1, 106))
    assert summaries == [(105, 0, 0)]


def test_worker_flushes_aggregate_stats_after_file_failures(tmp_path, monkeypatch):
    class _StatsStore:
        ffprobe_path = "mock-ffprobe"

        def __init__(self):
            self.saved_ids = []

        @staticmethod
        def probe_file(path, _should_cancel=None):
            if Path(path).name == "movie-2.mkv":
                return None
            return {"streams": [{"index": 0, "codec_type": "video"}], "format": {}}

        def save_probe_result(self, file_id, _data):
            self.saved_ids.append(file_id)

    util = _StatsStore()
    worker = _create_stats_worker(tmp_path, 5, util, monkeypatch)
    stats_updates = []
    summaries = []
    worker.stats_updated.connect(lambda _label, stats: stats_updates.append(stats))
    worker.scan_summary.connect(lambda *summary: summaries.append(summary))

    worker.run()

    assert [stats.probed_files for stats in stats_updates] == [1, 2, 3, 4]
    assert summaries == [(4, 0, 1)]


def test_worker_flushes_aggregate_stats_when_cancelled_after_a_saved_probe(
    tmp_path, monkeypatch
):
    cancellation = {"requested": False}

    class _StatsStore:
        ffprobe_path = "mock-ffprobe"

        def __init__(self):
            self.saved_ids = []

        @staticmethod
        def probe_file(_path, _should_cancel=None):
            return {"streams": [{"index": 0, "codec_type": "video"}], "format": {}}

        def save_probe_result(self, file_id, _data):
            self.saved_ids.append(file_id)
            if len(self.saved_ids) == 3:
                cancellation["requested"] = True

    class _CancellableWorker(FfprobeWorker):
        def isInterruptionRequested(self) -> bool:
            return cancellation["requested"]

    util = _StatsStore()
    worker = _create_stats_worker(
        tmp_path, 60, util, monkeypatch, worker_type=_CancellableWorker
    )
    stats_updates = []
    stages = []
    worker.stats_updated.connect(lambda _label, stats: stats_updates.append(stats))
    worker.progress_stage.connect(stages.append)

    worker.run()

    assert [stats.probed_files for stats in stats_updates] == [1, 2, 3]
    assert "Scan cancelled" in stages


def test_probe_file_logs_ffprobe_error_details(tmp_path, monkeypatch, caplog):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))
    process = MagicMock()
    process.returncode = 1
    process.communicate.return_value = ("", "invalid input")
    monkeypatch.setattr(
        "MyVideoExplorer.utils.media.ffprobe_util.subprocess.Popen",
        MagicMock(return_value=process),
    )

    with caplog.at_level(logging.WARNING):
        assert util.probe_file("broken.mkv") is None

    assert "invalid input" in caplog.text
    assert process.communicate.call_args.kwargs == {"timeout": 0.1}


def test_probe_file_should_report_a_missing_ffprobe_binary(
    tmp_path, monkeypatch, caplog
):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))
    monkeypatch.setattr(
        "MyVideoExplorer.utils.media.ffprobe_util.subprocess.Popen",
        MagicMock(side_effect=FileNotFoundError("ffprobe missing")),
    )

    with caplog.at_level(logging.ERROR):
        assert util.probe_file("movie.mkv") is None

    assert "ffprobe binary not found" in caplog.text


def test_probe_file_should_terminate_process_when_cancelled(tmp_path, monkeypatch):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))
    process = MagicMock()
    process.poll.return_value = None
    process.communicate.side_effect = [
        subprocess.TimeoutExpired("ffprobe", 0.1),
        ("", ""),
    ]
    monkeypatch.setattr(
        "MyVideoExplorer.utils.media.ffprobe_util.subprocess.Popen",
        MagicMock(return_value=process),
    )
    cancellation_checks = iter((False, True))

    result = util.probe_file(
        "slow.mkv", should_cancel=lambda: next(cancellation_checks)
    )

    assert result is None
    process.terminate.assert_called_once_with()
    process.kill.assert_not_called()
    assert process.communicate.call_count == 2


def test_save_probe_result_should_validate_before_replacing_existing_streams(tmp_path):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))
    util.save_probe_result(1, {"streams": [{"codec_type": "video", "index": 0}]})

    with pytest.raises(TypeError, match="streams"):
        util.save_probe_result(1, {})

    with duckdb.connect(util.db_path) as con:
        assert con.execute(
            "SELECT COUNT(*) FROM media_file_video WHERE media_file_id = 1"
        ).fetchone() == (1,)

    util.save_probe_result(1, {"streams": []})
    with duckdb.connect(util.db_path) as con:
        assert con.execute(
            "SELECT COUNT(*) FROM media_file_video WHERE media_file_id = 1"
        ).fetchone() == (0,)


def test_save_probe_result_should_reject_malformed_stream_entries(tmp_path):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))

    with pytest.raises(ValueError, match="codec_type"):
        util.save_probe_result(1, {"streams": [{}]})


def test_save_probe_result_should_rollback_when_stream_persistence_fails(
    tmp_path, monkeypatch
):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))
    util.save_probe_result(
        1, {"streams": [{"codec_type": "video", "index": 0, "codec_name": "h264"}]}
    )
    monkeypatch.setattr(
        "MyVideoExplorer.utils.media.ffprobe_util.db_query.DbQuery.FfprobeVideo.UPSERT",
        "INVALID SQL",
    )

    with pytest.raises(duckdb.ParserException):
        util.save_probe_result(
            1,
            {"streams": [{"codec_type": "video", "index": 0, "codec_name": "hevc"}]},
        )

    with duckdb.connect(util.db_path) as con:
        rows = con.execute(
            "SELECT codec_name FROM media_file_video WHERE media_file_id = 1"
        ).fetchall()
    assert rows == [("h264",)]


def test_save_probe_result_should_fall_back_to_container_bitrate(tmp_path):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))
    util.save_probe_result(
        1,
        {
            "streams": [
                {"codec_type": "video", "index": 0},
                {"codec_type": "audio", "index": 1},
            ],
            "format": {"bit_rate": "100000"},
        },
    )

    with duckdb.connect(util.db_path) as con:
        video_row = con.execute(
            "SELECT bitrate FROM media_file_video WHERE media_file_id = 1"
        ).fetchone()
        audio_row = con.execute(
            "SELECT bitrate FROM media_file_audio WHERE media_file_id = 1"
        ).fetchone()

    # Missing video bitrate falls back to format.bit_rate
    assert video_row == (100000,)
    assert audio_row == (None,)


@pytest.mark.parametrize(
    ("probe_results", "missing_files", "expected_summary", "expected_errors"),
    [
        (
            {"failed-one.mkv": None, "failed-two.mkv": None},
            set(),
            (0, 0, 2),
            2,
        ),
        (
            {"successful.mkv": {"streams": []}, "failed.mkv": None},
            {"missing.mkv"},
            (1, 1, 1),
            1,
        ),
    ],
)
def test_worker_reports_probe_failures_and_missing_files_separately(
    tmp_path,
    monkeypatch,
    probe_results,
    missing_files,
    expected_summary,
    expected_errors,
):
    db_path = tmp_path / "media.db"
    file_paths = {name: tmp_path / name for name in [*probe_results, *missing_files]}
    for name, file_path in file_paths.items():
        if name not in missing_files:
            file_path.touch()

    FfprobeUtil(str(tmp_path), str(db_path))
    with duckdb.connect(str(db_path)) as con:
        for file_id, file_path in enumerate(file_paths.values(), start=1):
            con.execute(
                "INSERT INTO media_file (id, file_path) VALUES (?, ?)",
                (file_id, file_path.as_posix()),
            )

    saved_file_ids = []

    class _ProbeUtil:
        def __init__(self, _ffmpeg_folder, _db_path):
            self.ffprobe_path = "mock-ffprobe"

        def probe_file(self, file_path, should_cancel=None):
            assert callable(should_cancel)
            return probe_results[Path(file_path).name]

        def save_probe_result(self, file_id, _probe_data):
            saved_file_ids.append(file_id)

    monkeypatch.setattr(
        "MyVideoExplorer.utils.media.ffprobe_worker.FfprobeUtil", _ProbeUtil
    )
    worker = FfprobeWorker(
        ffmpeg_folder=str(tmp_path),
        media_config={"label": "Movies"},
        scan_new_only=False,
        file_util=MagicMock(),
    )
    worker._get_db_path = lambda: str(db_path)
    summaries = []
    errors = []
    worker.scan_summary.connect(lambda *summary: summaries.append(summary))
    worker.error.connect(errors.append)

    worker.run()

    assert summaries == [expected_summary]
    assert len(errors) == expected_errors
    assert len(saved_file_ids) == expected_summary[0]
