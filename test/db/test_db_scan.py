from __future__ import annotations

import datetime as dt
import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from threading import Event

import duckdb
import pytest

from MyVideoExplorer.db.db_scan import DbScanUtil
from MyVideoExplorer.db.models.media_path_stats import MediaPathStats
from MyVideoExplorer.utils.media.ffprobe_util import FfprobeUtil


class TestDbScanUtil:
    @pytest.fixture
    def db_path(self, tmp_path):
        return str(tmp_path / "test.db")

    @pytest.fixture
    def db_util(self, db_path):
        return DbScanUtil(db_path)

    def test_init_db_should_create_tables(self, db_path):
        DbScanUtil(db_path)
        assert Path(db_path).exists()
        con = duckdb.connect(db_path)
        tables = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        table_names = [table[0] for table in tables]
        assert "media_file" in table_names
        assert "media_path_stats" in table_names
        con.close()

    def test_save_and_get_stats_should_persist_and_retrieve_stats(
        self, db_util, db_path
    ):
        stats = {
            "media_path": "/test/path",
            "subfolders_count": 1,
            "files_count": 2,
            "images_count": 0,
            "videos_count": 1,
            "nfo_count": 0,
            "other_count": 0,
            "last_scanned": dt.datetime.now(dt.UTC),
        }
        db_util.save_stats(stats)
        retrieved = db_util.get_stats("/test/path")
        assert retrieved is not None
        assert isinstance(retrieved, MediaPathStats)
        assert retrieved.media_path == "/test/path"
        assert retrieved.subfolders_count == 1
        assert retrieved.files_count == 2

    def test_save_stats_failure_should_roll_back_transaction(
        self, db_util, db_path, monkeypatch
    ):
        def failing_save(con, _stats):
            con.execute("CREATE TABLE transaction_probe (value INTEGER)")
            raise RuntimeError("forced save failure")

        monkeypatch.setattr(db_util, "_save_stats", failing_save)

        with pytest.raises(RuntimeError, match="forced save failure"):
            db_util.save_stats({})

        with duckdb.connect(db_path) as con:
            probe = con.execute(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_name = 'transaction_probe'"
            ).fetchone()
        assert probe is None

    def test_save_media_should_insert_records(self, db_util, db_path):
        media_list = [
            {"file_path": "/test/path/video1.mp4", "metadata": {"title": "Movie 1"}},
            {"file_path": "/test/path/video2.mp4", "metadata": {"title": "Movie 2"}},
        ]
        db_util.save_media(media_list, "/test/path")
        con = duckdb.connect(db_path)
        data = con.execute("SELECT file_path, title FROM media_file").fetchall()
        assert len(data) == 2
        assert data[0][0] == "/test/path/video1.mp4"
        assert data[0][1] == "video1"
        con.close()

    def test_incremental_save_should_preserve_known_files_and_prune_missing_files(
        self, tmp_path, db_util
    ):
        media_path = tmp_path / "media"
        media_path.mkdir()
        existing_file = media_path / "existing.mp4"
        removed_file = media_path / "removed.mp4"
        new_file = media_path / "new.mp4"
        existing_file.write_text("original")
        removed_file.write_text("removed")
        new_file.write_text("new")

        db_util.save_media(
            [
                {
                    "file_path": str(existing_file),
                    "metadata": {"plot": "Keep this metadata"},
                },
                {"file_path": str(removed_file), "metadata": {"plot": "Remove"}},
            ],
            str(media_path),
        )
        existing_file.write_text("changed after the previous scan")
        removed_file.unlink()

        known_paths = db_util.get_media_file_paths(str(media_path))
        db_util.save_media(
            [{"file_path": str(new_file), "metadata": {"plot": "New metadata"}}],
            str(media_path),
            discovered_file_paths=[str(existing_file), str(new_file)],
            require_files=True,
        )

        with duckdb.connect(db_util.db_path) as con:
            rows = con.execute(
                "SELECT file_path, plot FROM media_file WHERE media_path = ?",
                (db_util.path_utils.normalize_path(str(media_path)),),
            ).fetchall()

        rows_by_path = {row[0]: row[1] for row in rows}
        normalized_existing = db_util.path_utils.normalize_path(str(existing_file))
        normalized_removed = db_util.path_utils.normalize_path(str(removed_file))
        normalized_new = db_util.path_utils.normalize_path(str(new_file))
        assert known_paths == {normalized_existing, normalized_removed}
        assert rows_by_path == {
            normalized_existing: "Keep this metadata",
            normalized_new: "New metadata",
        }

    def test_save_media_blank_score_should_store_null(self, db_util, db_path):
        db_util.save_media(
            [{"file_path": "/test/path/video.mp4", "metadata": {"score": ""}}],
            "/test/path",
        )

        with duckdb.connect(db_path) as con:
            score = con.execute("SELECT score FROM media_file").fetchone()

        assert score == (None,)

    @pytest.mark.parametrize(
        ("year", "score", "runtime"),
        [
            ("not-a-year", "not-a-score", "not-a-runtime"),
            ("40000", "100.00", "600"),
        ],
    )
    def test_save_media_invalid_metadata_numbers_should_use_safe_values(
        self, db_util, db_path, year, score, runtime
    ):
        db_util.save_media(
            [
                {
                    "file_path": "/test/path/video.mp4",
                    "metadata": {"year": year, "score": score, "runtime": runtime},
                }
            ],
            "/test/path",
        )

        with duckdb.connect(db_path) as con:
            row = con.execute("SELECT year, score, runtime FROM media_file").fetchone()

        assert row == (None, None, 0)

    def test_media_metadata_should_be_normalized_to_duckdb_python_types(self):
        metadata = DbScanUtil._normalize_media_metadata(
            {
                "year": "2024",
                "plot": " Plot ",
                "score": "8.25",
                "rated": " PG-13 ",
                "runtime": "10",
                "tags": [" Tag ", None, 7],
                "genres": "Drama, Science Fiction",
                "actors": [{"name": " Actor "}],
                "directors": [" Director "],
            },
            "/media/video.mp4",
        )

        assert metadata["year"] == 2024
        assert type(metadata["year"]) is int
        assert metadata["plot"] == "Plot"
        assert metadata["score"] == Decimal("8.25")
        assert isinstance(metadata["score"], Decimal)
        assert metadata["rated"] == "PG-13"
        assert metadata["runtime"] == 600
        assert type(metadata["runtime"]) is int
        assert metadata["tags"] == ["Tag", "7"]
        assert metadata["genres"] == ["Drama", "Science Fiction"]
        assert metadata["actors"] == ["Actor"]
        assert metadata["directors"] == ["Director"]

    def test_save_media_cleanup_does_not_remove_sibling_roots(self, db_util, db_path):
        db_util.save_media(
            [{"file_path": "/media/movie.mp4", "metadata": {"title": "Movie"}}],
            "/media",
        )
        db_util.save_media(
            [{"file_path": "/media2/movie.mp4", "metadata": {"title": "Sibling"}}],
            "/media2",
        )

        db_util.save_media(
            [{"file_path": "/media/movie.mp4", "metadata": {"title": "Movie"}}],
            "/media",
        )

        with duckdb.connect(db_path) as con:
            paths = {
                row[0]
                for row in con.execute("SELECT file_path FROM media_file").fetchall()
            }
        assert paths == {"/media/movie.mp4", "/media2/movie.mp4"}

    def test_empty_scan_removes_only_the_scanned_media_root(self, db_util, db_path):
        db_util.save_media(
            [{"file_path": "/media/movie.mp4", "metadata": {"title": "Movie"}}],
            "/media",
        )
        db_util.save_media(
            [{"file_path": "/media2/movie.mp4", "metadata": {"title": "Sibling"}}],
            "/media2",
        )

        db_util.save_media([], "/media")

        with duckdb.connect(db_path) as con:
            paths = {
                row[0]
                for row in con.execute("SELECT file_path FROM media_file").fetchall()
            }
        assert paths == {"/media2/movie.mp4"}

    def test_save_media_rescan_should_preserve_ids_and_only_invalidate_changed_probe_rows(
        self, db_util, db_path, tmp_path
    ):
        media = tmp_path / "media"
        media.mkdir()
        unchanged, changed, removed = (
            media / name for name in ("a.mp4", "b.mp4", "c.mp4")
        )
        for path in (unchanged, changed, removed):
            path.write_bytes(b"video")

        def records(paths):
            return [{"file_path": str(path)} for path in paths]

        db_util.save_media(records((unchanged, changed, removed)), str(media))
        with duckdb.connect(db_path) as con:
            ids = dict(con.execute("SELECT file_path, id FROM media_file").fetchall())
            con.execute("UPDATE media_file SET ffprobe_scanned_at = CURRENT_TIMESTAMP")
            for table in (
                "media_file_video",
                "media_file_audio",
                "media_file_subtitle",
            ):
                for index, file_id in enumerate(ids.values(), 1):
                    con.execute(
                        f"INSERT INTO {table} (id, media_file_id, stream_index) VALUES (?, ?, 0)",
                        (index, file_id),
                    )
        # A same-size edit should invalidate metadata even when the size is unchanged.
        previous_mtime = changed.stat().st_mtime_ns
        changed.write_bytes(b"other")
        os.utime(
            changed, ns=(previous_mtime + 2_000_000_000, previous_mtime + 2_000_000_000)
        )
        removed.unlink()
        db_util.save_media(records((unchanged, changed)), str(media))
        with duckdb.connect(db_path) as con:
            after = dict(con.execute("SELECT file_path, id FROM media_file").fetchall())
            assert after == {
                unchanged.as_posix(): ids[unchanged.as_posix()],
                changed.as_posix(): ids[changed.as_posix()],
            }
            assert con.execute(
                "SELECT id FROM media_file WHERE ffprobe_scanned_at IS NOT NULL"
            ).fetchall() == [(ids[unchanged.as_posix()],)]
            for table in (
                "media_file_video",
                "media_file_audio",
                "media_file_subtitle",
            ):
                assert con.execute(f"SELECT media_file_id FROM {table}").fetchall() == [
                    (ids[unchanged.as_posix()],)
                ]

    def test_save_media_legacy_fingerprint_should_establish_baseline_then_invalidate_after_change(
        self, db_util, db_path, tmp_path
    ):
        media = tmp_path / "media"
        media.mkdir()
        video = media / "legacy.mp4"
        video.write_bytes(b"video")
        db_util.save_media([{"file_path": str(video)}], str(media))

        with duckdb.connect(db_path) as con:
            row = con.execute(
                "SELECT id FROM media_file WHERE file_path = ?", (video.as_posix(),)
            ).fetchone()
            assert row is not None
            file_id = row[0]
            con.execute(
                "UPDATE media_file SET file_size = NULL, file_mtime_ns = NULL WHERE id = ?",
                (file_id,),
            )
            for index, table in enumerate(
                ("media_file_video", "media_file_audio", "media_file_subtitle"),
                start=1,
            ):
                con.execute(
                    f"INSERT INTO {table} (id, media_file_id, stream_index) VALUES (?, ?, 0)",
                    (index, file_id),
                )
            con.execute(
                "UPDATE media_file SET ffprobe_scanned_at = CURRENT_TIMESTAMP "
                "WHERE id = ?",
                (file_id,),
            )

        previous_mtime = video.stat().st_mtime_ns
        video.write_bytes(b"other")
        os.utime(video, ns=(previous_mtime + 2_000_000_000,) * 2)
        db_util.save_media([{"file_path": str(video)}], str(media))

        with duckdb.connect(db_path) as con:
            assert con.execute(
                "SELECT file_size, file_mtime_ns FROM media_file WHERE id = ?",
                (file_id,),
            ).fetchone() == (video.stat().st_size, video.stat().st_mtime_ns)
            for table in (
                "media_file_video",
                "media_file_audio",
                "media_file_subtitle",
            ):
                assert con.execute(f"SELECT media_file_id FROM {table}").fetchall() == [
                    (file_id,)
                ]

        ffprobe_util = FfprobeUtil(str(tmp_path), db_path)
        assert file_id in ffprobe_util.get_scanned_file_ids()

        previous_mtime = video.stat().st_mtime_ns
        video.write_bytes(b"again")
        os.utime(video, ns=(previous_mtime + 2_000_000_000,) * 2)
        db_util.save_media([{"file_path": str(video)}], str(media))

        with duckdb.connect(db_path) as con:
            for table in (
                "media_file_video",
                "media_file_audio",
                "media_file_subtitle",
            ):
                assert (
                    con.execute(f"SELECT media_file_id FROM {table}").fetchall() == []
                )
        assert file_id not in ffprobe_util.get_scanned_file_ids()

        ffprobe_util.save_probe_result(
            file_id,
            {
                "streams": [
                    {"codec_type": "video", "index": 0, "codec_name": "h264"},
                    {"codec_type": "audio", "index": 1, "codec_name": "aac"},
                    {"codec_type": "subtitle", "index": 2, "codec_name": "srt"},
                ],
                "format": {},
            },
        )
        assert file_id in ffprobe_util.get_scanned_file_ids()
        with duckdb.connect(db_path) as con:
            for table in (
                "media_file_video",
                "media_file_audio",
                "media_file_subtitle",
            ):
                assert con.execute(f"SELECT media_file_id FROM {table}").fetchall() == [
                    (file_id,)
                ]

    @pytest.mark.parametrize("cancel_at", [10, 25, 85, 90, 100])
    def test_save_media_cancellation_should_roll_back_media_and_stats(
        self, db_util, db_path, tmp_path, cancel_at
    ):
        media = tmp_path / "media"
        media.mkdir()
        old = media / "old.mp4"
        old.write_bytes(b"old")
        new = media / "new.mp4"
        new.write_bytes(b"new")
        stats = {
            "media_path": str(media),
            "subfolders_count": 0,
            "files_count": 1,
            "images_count": 0,
            "videos_count": 1,
            "nfo_count": 0,
            "other_count": 0,
            "last_scanned": dt.datetime.now(dt.UTC),
        }
        db_util.save_media([{"file_path": str(old)}], str(media), stats=stats)
        updated_stats = dict(stats, files_count=2, videos_count=2)

        def cancel_during_save(percent, _label):
            if percent >= cancel_at:
                raise InterruptedError("cancelled")

        with pytest.raises(InterruptedError):
            db_util.save_media(
                [{"file_path": str(new)}],
                str(media),
                cancel_during_save,
                stats=updated_stats,
            )
        with duckdb.connect(db_path) as con:
            assert con.execute("SELECT file_path FROM media_file").fetchall() == [
                (old.as_posix(),)
            ]
        assert db_util.get_stats(str(media)).files_count == 1

    def test_save_media_missing_file_should_not_publish_scan(
        self, db_util, db_path, tmp_path
    ):
        media = tmp_path / "media"
        media.mkdir()
        old = media / "old.mp4"
        old.touch()
        db_util.save_media([{"file_path": str(old)}], str(media))
        with pytest.raises(OSError):
            db_util.save_media(
                [{"file_path": str(media / "vanished.mp4")}],
                str(media),
                require_files=True,
            )
        with duckdb.connect(db_path) as con:
            assert con.execute("SELECT file_path FROM media_file").fetchall() == [
                (old.as_posix(),)
            ]

    def test_save_media_cancellation_after_first_batch_should_roll_back_all_batches(
        self, db_util, db_path, tmp_path
    ):
        media = tmp_path / "media"
        media.mkdir()
        old = media / "old.mp4"
        old.write_bytes(b"old")
        stats = {
            "media_path": str(media),
            "subfolders_count": 0,
            "files_count": 1,
            "images_count": 0,
            "videos_count": 1,
            "nfo_count": 0,
            "other_count": 0,
            "last_scanned": dt.datetime.now(dt.UTC),
        }
        db_util.save_media([{"file_path": str(old)}], str(media), stats=stats)

        new_files = [media / f"new_{index}.mp4" for index in range(401)]
        for path in new_files:
            path.touch()
        progress = []

        def cancel_after_first_batch(percent, _label):
            progress.append(percent)
            if percent == 54:
                raise InterruptedError("cancelled after first batch")

        with pytest.raises(InterruptedError, match="first batch"):
            db_util.save_media(
                [{"file_path": str(path)} for path in new_files],
                str(media),
                cancel_after_first_batch,
                stats=dict(
                    stats, files_count=len(new_files), videos_count=len(new_files)
                ),
                require_files=True,
            )

        assert 54 in progress
        with duckdb.connect(db_path) as con:
            assert con.execute("SELECT file_path FROM media_file").fetchall() == [
                (old.as_posix(),)
            ]
        assert db_util.get_stats(str(media)).files_count == 1

    def test_concurrent_scans_should_preserve_each_media_root_snapshot(
        self, db_util, db_path
    ):
        roots = ("/media-a", "/media-b")

        def scan_stats(root, files_count):
            return {
                "media_path": root,
                "subfolders_count": 0,
                "files_count": files_count,
                "images_count": 0,
                "videos_count": files_count,
                "nfo_count": 0,
                "other_count": 0,
                "last_scanned": dt.datetime.now(dt.UTC),
            }

        for root in roots:
            db_util.save_media(
                [{"file_path": f"{root}/old.mp4"}],
                root,
                stats=scan_stats(root, 1),
            )

        first_scan_paused = Event()
        release_first_scan = Event()

        def pause_first_scan(percent, _label):
            if percent == 25:
                first_scan_paused.set()
                if not release_first_scan.wait(timeout=10):
                    raise TimeoutError("concurrent scan did not finish")

        def run_scan(root, progress_callback=None, release_when_done=False):
            try:
                db_util.save_media(
                    [{"file_path": f"{root}/new.mp4"}],
                    root,
                    progress_callback,
                    stats=scan_stats(root, 2),
                )
            except Exception as exc:  # noqa: BLE001 - concurrency test collects errors
                return exc
            finally:
                if release_when_done:
                    release_first_scan.set()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(run_scan, roots[0], pause_first_scan)
            assert first_scan_paused.wait(timeout=10)
            second = executor.submit(run_scan, roots[1], None, True)
            outcomes = [first.result(timeout=15), second.result(timeout=15)]

        assert any(outcome is None for outcome in outcomes)

        with duckdb.connect(db_path) as con:
            paths_by_root = {
                root: con.execute(
                    "SELECT file_path FROM media_file WHERE media_path = ?", (root,)
                ).fetchall()
                for root in roots
            }
        for root, paths in paths_by_root.items():
            assert paths in [[(f"{root}/old.mp4",)], [(f"{root}/new.mp4",)]]
            expected_count = 1 if paths[0][0].endswith("old.mp4") else 2
            stats = db_util.get_stats(root)
            assert stats is not None
            assert stats.files_count == expected_count

    @pytest.mark.parametrize("clear_size", [False, True])
    def test_save_media_legacy_mtime_should_preserve_probe_when_size_matches(
        self, db_util, db_path, tmp_path, clear_size
    ):
        media = tmp_path / "media"
        media.mkdir()
        video = media / "movie.mp4"
        video.write_bytes(b"video")
        db_util.save_media([{"file_path": str(video)}], str(media))
        with duckdb.connect(db_path) as con:
            row = con.execute("SELECT id FROM media_file").fetchone()
            assert row is not None
            file_id = row[0]
            con.execute("UPDATE media_file SET file_mtime_ns = NULL")
            if clear_size:
                con.execute("UPDATE media_file SET file_size = NULL")
            con.execute(
                "INSERT INTO media_file_video (id, media_file_id, stream_index) VALUES (1, ?, 0)",
                (file_id,),
            )
        db_util.save_media([{"file_path": str(video)}], str(media))
        with duckdb.connect(db_path) as con:
            assert con.execute(
                "SELECT media_file_id FROM media_file_video"
            ).fetchall() == [(file_id,)]
            row = con.execute("SELECT file_mtime_ns FROM media_file").fetchone()
            assert row is not None
            assert row[0] == video.stat().st_mtime_ns
