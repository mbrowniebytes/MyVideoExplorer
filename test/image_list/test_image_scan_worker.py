from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest
from PySide6.QtGui import QImage

from MyVideoExplorer.image_list.image_scan_result import ImageScanResult
from MyVideoExplorer.image_list.image_scan_worker import ImageScanWorker
from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.media.nfo_parse_util import NfoParseUtil


@pytest.mark.parametrize(
    ("preferred_name", "expected_name"),
    [
        (None, "poster.jpg"),
        ("selected.jpg", "selected.jpg"),
        ("missing.jpg", "poster.jpg"),
    ],
)
def test_image_scan_worker_returns_selected_image_and_metadata(
    tmp_path, qtbot, monkeypatch, preferred_name, expected_name
):
    folder = tmp_path / "movie"
    folder.mkdir()
    for image_name in ("poster.jpg", "selected.jpg"):
        source = QImage(20, 10, QImage.Format.Format_RGB32)
        source.fill(0x224466)
        assert source.save(str(folder / image_name))
    (folder / "movie.nfo").write_text(
        "<movie><title>Worker Result</title></movie>", encoding="utf-8"
    )

    file_util = FileUtil(MagicMock())
    nfo_parser = NfoParseUtil(file_util)
    parser_thread_ids = []
    parse_nfo_folder = nfo_parser._parse_nfo_folder

    def track_parse_thread(folder_path: str):
        parser_thread_ids.append(threading.get_ident())
        return parse_nfo_folder(folder_path)

    monkeypatch.setattr(nfo_parser, "_parse_nfo_folder", track_parse_thread)
    preferred_path = (
        FileUtil.normalize_path(folder / preferred_name) if preferred_name else None
    )
    worker = ImageScanWorker(
        file_util,
        str(folder),
        threading.Event(),
        nfo_parser,
        preferred_path,
    )

    with qtbot.waitSignal(worker.completed, timeout=3000) as completed:
        worker.start()
    worker.wait()

    result = completed.args[0]
    expected_path = FileUtil.normalize_path(folder / expected_name)
    assert isinstance(result, ImageScanResult)
    assert result.selected_image_path == expected_path
    assert result.poster_path == FileUtil.normalize_path(folder / "poster.jpg")
    assert result.image_data is not None
    assert not result.image_data.isNull()
    assert result.nfo is not None
    assert result.nfo["title"] == "Worker Result"
    assert parser_thread_ids
    assert parser_thread_ids[0] != threading.get_ident()


def test_image_scan_worker_emits_cancelled_without_partial_result(
    tmp_path, qtbot, monkeypatch
):
    folder = tmp_path / "movie"
    folder.mkdir()
    for index in range(10):
        (folder / f"image-{index:02d}.jpg").touch()

    file_util = FileUtil(MagicMock())
    nfo_parser = NfoParseUtil(file_util)
    cancel_event = threading.Event()
    original_get_images = file_util.get_images_from_folder
    poll_count = 0

    def cancel_during_enumeration(
        folder_path: str, cancellation_probe=None
    ) -> tuple[list[str], str | None]:
        nonlocal poll_count
        assert cancellation_probe is not None

        def cancellation_probe_with_checkpoint() -> bool:
            nonlocal poll_count
            poll_count += 1
            if poll_count == 4:
                cancel_event.set()
            return cancellation_probe()

        return original_get_images(folder_path, cancellation_probe_with_checkpoint)

    monkeypatch.setattr(file_util, "get_images_from_folder", cancel_during_enumeration)
    worker = ImageScanWorker(file_util, str(folder), cancel_event, nfo_parser)
    completed_results = []
    failures = []
    worker.completed.connect(completed_results.append)
    worker.failed.connect(failures.append)

    with qtbot.waitSignal(worker.cancelled, timeout=3000):
        worker.start()
    worker.wait()

    assert poll_count == 4
    assert completed_results == []
    assert failures == []
