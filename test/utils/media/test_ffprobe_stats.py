from __future__ import annotations

from unittest.mock import MagicMock

import duckdb
import pytest

from MyVideoExplorer.db.ffprobe_repository import FfprobeRepository
from MyVideoExplorer.utils.media.ffprobe_util import FfprobeUtil


def test_ffprobe_stats_count_only_metadata_tables(tmp_path):
    db_path = str(tmp_path / "media.db")
    util = FfprobeUtil(str(tmp_path), db_path)
    with duckdb.connect(db_path) as con:
        con.execute(
            "INSERT INTO media_file (id, file_path) VALUES (1, 'movie.mkv'), "
            "(2, 'audio-only.mp4')"
        )

    util.save_probe_result(
        1,
        {
            "streams": [
                {"index": 0, "codec_type": "video", "width": 1920, "height": 1080},
                {"index": 1, "codec_type": "audio", "channels": 2},
                {"index": 2, "codec_type": "subtitle", "codec_name": "subrip"},
            ],
            "format": {},
        },
    )
    util.save_probe_result(
        2,
        {
            "streams": [
                {"index": 0, "codec_type": "audio", "channels": 2},
            ],
            "format": {},
        },
    )

    stats = util.get_stats()

    assert stats.probed_files == 2
    assert stats.video_streams == 1
    assert stats.audio_streams == 2
    assert stats.subtitle_streams == 1
    assert stats.last_probed is not None


def test_audio_only_probe_should_be_recorded_as_successfully_scanned(tmp_path):
    db_path = str(tmp_path / "media.db")
    util = FfprobeUtil(str(tmp_path), db_path)
    with duckdb.connect(db_path) as con:
        con.execute(
            "INSERT INTO media_file (id, file_path) VALUES (1, 'audio-only.mp4')"
        )

    util.save_probe_result(
        1,
        {"streams": [{"index": 0, "codec_type": "audio"}], "format": {}},
    )

    assert util.get_scanned_file_ids() == {1}
    assert util.get_stats().probed_files == 1
    assert util.get_stats().video_streams == 0


def test_missing_video_bitrate_should_fall_back_to_container_bitrate(tmp_path):
    db_path = str(tmp_path / "media.db")
    util = FfprobeUtil(str(tmp_path), db_path)

    util.save_probe_result(
        1,
        {
            "streams": [
                {"index": 0, "codec_type": "video"},
                {"index": 1, "codec_type": "video", "bit_rate": "1500000"},
                {"index": 2, "codec_type": "audio"},
                {"index": 3, "codec_type": "audio", "bit_rate": "128000"},
            ],
            "format": {"bit_rate": "2000000"},
        },
    )

    with duckdb.connect(db_path) as con:
        video_bitrates = con.execute(
            "SELECT stream_index, bitrate FROM media_file_video "
            "WHERE media_file_id = 1 ORDER BY stream_index"
        ).fetchall()
        audio_bitrates = con.execute(
            "SELECT stream_index, bitrate FROM media_file_audio "
            "WHERE media_file_id = 1 ORDER BY stream_index"
        ).fetchall()

    # Missing video bitrate falls back to format.bit_rate minus known audio
    # bitrate (2000000 - 128000); explicit stream bitrate is kept.
    assert video_bitrates == [(0, 1872000), (1, 1500000)]
    assert audio_bitrates == [(2, None), (3, 128000)]


def test_scanned_id_query_failure_should_propagate(tmp_path, monkeypatch):
    util = FfprobeUtil(str(tmp_path), str(tmp_path / "media.db"))
    monkeypatch.setattr(
        util.db_service,
        "open",
        MagicMock(side_effect=RuntimeError("metadata table unavailable")),
    )

    with pytest.raises(RuntimeError, match="metadata table unavailable"):
        util.get_scanned_file_ids()


def test_repository_should_read_video_files_and_scanned_ids(tmp_path):
    db_path = str(tmp_path / "media.db")
    repository = FfprobeRepository(db_path)
    repository.ensure_schema()
    with duckdb.connect(db_path) as connection:
        connection.execute(
            "INSERT INTO media_file (id, file_path) VALUES (?, ?)",
            (7, "/media/movie.mkv"),
        )

    assert repository.list_video_files((".mkv",)) == [(7, "/media/movie.mkv")]
    assert repository.get_scanned_file_ids() == set()
