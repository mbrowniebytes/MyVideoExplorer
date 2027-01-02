from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from MyVideoExplorer.utils.filesystem.file_util import (
    VALID_PATH_PATTERN,
    FileUtil,
    FileUtils,
    validate_path,
)
from MyVideoExplorer.utils.filesystem.file_util_scan_cancelled_error import (
    FileUtilScanCancelledError,
)
from MyVideoExplorer.utils.media.media_constants import DEFAULT_GENRES


class MockDirEntry:
    """Mock os.DirEntry for testing purposes."""

    def __init__(self, type: str, name: str, full_path: str, depth: int = 0):
        self.type = type
        self.name = name
        self.full_path = full_path
        self.depth = depth

    def is_file(self, follow_symlinks=False):  # type: ignore[empty-body]
        return self.type == "file"

    def is_dir(self, follow_symlinks=False):  # type: ignore[empty-body]
        return self.type == "dir"

    @property
    def path(self):
        return self.full_path


class TestFileUtil:
    def test_shared_genre_vocabulary_should_be_sorted_and_complete(self):
        assert tuple(sorted(DEFAULT_GENRES)) == DEFAULT_GENRES
        assert set(DEFAULT_GENRES) == {
            "Action",
            "Adventure",
            "Comedy",
            "Drama",
            "Mystery",
            "Sci-Fi",
            "Thriller",
        }

    @pytest.fixture
    def mock_log_util(self):
        return MagicMock()

    @pytest.fixture
    def file_util(self, mock_log_util):
        return FileUtil(log_util=mock_log_util)

    def test_determine_file_category(self, file_util):
        assert file_util.file_type.classify("test.mp4") == "video"
        assert file_util.file_type.classify("test.nfo") == "nfo"
        assert file_util.file_type.classify("test.jpg") == "image"
        assert file_util.file_type.classify("poster.png") == "poster"
        assert file_util.file_type.classify("test.txt") == "txt"

    def test_is_video_file(self, file_util):
        assert file_util.is_video_file("test.mkv") is True
        assert file_util.is_video_file("test.txt") is False

    def test_normalize_path_converts_windows_separators_to_posix(self):
        assert FileUtils.normalize_path(r"D:\Media\Films\Movie.mkv") == (
            "D:/Media/Films/Movie.mkv"
        )

    def test_is_same_or_descendant_respects_path_boundaries(self):
        assert FileUtils.is_same_or_descendant("/media/films/movie.mkv", "/media")
        assert FileUtils.is_same_or_descendant("/media", "/media")
        assert not FileUtils.is_same_or_descendant("/media2/movie.mkv", "/media")

    def test_path_identity_should_preserve_names_and_reject_traversal_roots(self):
        assert FileUtils.normalize_path("/media/film ").endswith("/film ")
        assert FileUtils.path_identity("/media/film ").endswith("/film ")
        assert FileUtils.is_same_or_descendant("/media/film ", "/media")
        assert not FileUtils.is_same_or_descendant(
            "/media/../private/movie.mkv", "/media"
        )
        assert not FileUtils.is_same_or_descendant("/media/movie.mkv", "")
        assert FileUtils.path_identity("C:/Media") == FileUtils.path_identity(
            "c:\\media\\"
        )
        assert FileUtils.is_same_or_descendant("C:/Media/movie.mkv", "C:/")
        assert not FileUtils.is_same_or_descendant("C:/Media/movie.mkv", "C:")
        assert FileUtils.is_same_or_descendant("C:Media/movie.mkv", "C:")
        assert FileUtils.is_same_or_descendant(
            "//server/share/films/movie.mkv", "\\\\SERVER\\share"
        )

    def test_path_containment_should_remain_lexical_for_link_paths(
        self, monkeypatch, tmp_path
    ):
        def unexpected_resolve(*_args, **_kwargs):
            raise AssertionError("path identity must remain lexical")

        monkeypatch.setattr(Path, "resolve", unexpected_resolve)
        root = tmp_path / "root"
        linked_path = root / "linked" / "movie.mkv"

        assert FileUtils.is_same_or_descendant(linked_path, root)
        assert not FileUtils.is_same_or_descendant(tmp_path / "outside/movie.mkv", root)

    def test_posix_path_identity_should_follow_host_case_rules(self):
        identities_match = FileUtils.path_identity("/Media") == FileUtils.path_identity(
            "/media"
        )
        assert identities_match is (os.name == "nt")

    def test_case_distinct_directories_should_follow_host_filesystem_rules(
        self, tmp_path
    ):
        upper = tmp_path / "Media"
        upper.mkdir()
        lower = upper.with_name("media")

        assert upper.is_dir()
        assert (FileUtils.path_identity(upper) == FileUtils.path_identity(lower)) is (
            os.name == "nt"
        )

    @pytest.mark.parametrize("path_kind", ["missing", "not_directory"])
    def test_directory_listing_result_should_preserve_invalid_path_status(
        self, file_util, tmp_path, path_kind
    ):
        path = tmp_path / "missing"
        if path_kind == "not_directory":
            path = tmp_path / "file.txt"
            path.touch()

        result = file_util.list_directory_result(str(path))

        assert result.status == path_kind
        assert result.items == []

    def test_directory_listing_result_should_preserve_scan_failure(
        self, file_util, monkeypatch, tmp_path
    ):
        folder = tmp_path / "folder"
        folder.mkdir()
        scan_error = PermissionError("access denied")
        monkeypatch.setattr(
            file_util,
            "_scan_directory",
            lambda _path, _cancellation_probe=None: (_ for _ in ()).throw(scan_error),
        )

        result = file_util.list_directory_result(str(folder))

        assert result.status == "unreadable"
        assert result.error is scan_error
        assert result.items == []

    def test_directory_listing_result_should_keep_items_after_entry_failure(
        self, file_util, monkeypatch, tmp_path
    ):
        folder = tmp_path / "folder"
        folder.mkdir()
        valid_file = MockDirEntry("file", "valid.mkv", str(folder / "valid.mkv"))

        class FailingDirEntry:
            name = "unavailable.mkv"
            path = str(folder / name)

            def is_dir(self, **_kwargs):
                return False

            def is_file(self, **_kwargs):
                raise PermissionError("entry access denied")

        monkeypatch.setattr(
            file_util,
            "_scan_directory",
            lambda _path, _cancellation_probe=None: [
                valid_file,
                FailingDirEntry(),
            ],
        )

        result = file_util.list_directory_result(str(folder))

        assert result.status == "partial"
        assert result.skipped_entry_count == 1
        assert [item.name for item in result.items] == ["valid.mkv"]

    def test_directory_listing_result_should_stop_when_cancelled(
        self, file_util, tmp_path
    ):
        folder = tmp_path / "folder"
        folder.mkdir()

        with pytest.raises(FileUtilScanCancelledError):
            file_util.get_child_files_result(str(folder), lambda: True)

    def test_build_file_item_normalizes_to_posix(self, file_util, tmp_path):
        target = tmp_path / "movie.mp4"
        target.write_bytes(b"x")

        item = file_util.build_file_item(str(target))

        assert item.full_path == target.as_posix()
        assert "/" in item.full_path
        assert "\\" not in item.full_path

        poster = tmp_path / "folder-poster.png"
        poster.write_bytes(b"x")
        image = tmp_path / "image1.jpg"
        image.write_bytes(b"x")

        images, selected = file_util.get_images_from_folder(str(tmp_path))

        assert any(Path(img).as_posix() == image.as_posix() for img in images)
        assert selected in {image.as_posix(), poster.as_posix()}

    @patch("MyVideoExplorer.utils.filesystem.file_util.FileUtil._scan_directory")
    def test_get_images_from_folder_should_filter_and_order_images(
        self, _scan_directory, file_util
    ):
        # Test basic filtering: images only, video excluded, poster preferred
        _scan_directory.return_value = [
            MockDirEntry(
                type="file", name="image1.jpg", full_path="/test/image1.jpg", depth=0
            ),
            MockDirEntry(
                type="file",
                name="folder-poster.png",
                full_path="/test/folder-poster.png",
                depth=0,
            ),
            MockDirEntry(
                type="file", name="video.mp4", full_path="/test/video.mp4", depth=0
            ),
        ]

        images, poster = file_util.get_images_from_folder(".")
        assert len(images) == 2
        assert any("image1.jpg" in img for img in images)
        assert poster is not None
        assert "folder-poster.png" in poster

        # Test ordering: poster first, then fanart, then others
        _scan_directory.return_value = [
            MockDirEntry(
                type="file", name="other.jpg", full_path="/test/other.jpg", depth=0
            ),
            MockDirEntry(
                type="file",
                name="folder-poster.jpg",
                full_path="/test/poster.jpg",
                depth=0,
            ),
            MockDirEntry(
                type="file", name="fanart.jpg", full_path="/test/fanart.jpg", depth=0
            ),
        ]

        images, poster = file_util.get_images_from_folder(".")
        assert len(images) == 3
        assert "poster.jpg" in images[0]
        assert "fanart.jpg" in images[1]
        assert "other.jpg" in images[2]

    @pytest.mark.parametrize("cancel_on_poll", [4, 6])
    def test_get_images_from_folder_should_abort_when_probe_requests_cancellation(
        self, file_util, tmp_path, cancel_on_poll
    ):
        for index in range(4):
            (tmp_path / f"image-{index}.jpg").touch()

        poll_count = 0

        def cancellation_probe() -> bool:
            nonlocal poll_count
            poll_count += 1
            return poll_count == cancel_on_poll

        with pytest.raises(RuntimeError, match="cancelled"):
            file_util.get_images_from_folder(str(tmp_path), cancellation_probe)

        assert poll_count == cancel_on_poll

    def test_get_images_from_folder_with_probe_preserves_deterministic_order(
        self, file_util, tmp_path
    ):
        for name in ("image.jpg", "fanart.jpg", "poster.jpg", "movie.mkv"):
            (tmp_path / name).touch()

        images, poster = file_util.get_images_from_folder(str(tmp_path), lambda: False)

        assert images == [
            (tmp_path / "poster.jpg").as_posix(),
            (tmp_path / "fanart.jpg").as_posix(),
            (tmp_path / "image.jpg").as_posix(),
        ]
        assert poster == (tmp_path / "poster.jpg").as_posix()

    @patch("MyVideoExplorer.utils.filesystem.file_util.FileUtil._scan_directory")
    def test_get_images_from_folder_poster_priority(self, _scan_directory, file_util):
        _scan_directory.return_value = [
            MockDirEntry(
                type="file",
                name="movie-poster.jpg",
                full_path="/test/movie-poster.jpg",
                depth=0,
            ),
            MockDirEntry(
                type="file", name="poster.jpg", full_path="/test/poster.jpg", depth=0
            ),
        ]

        images, poster = file_util.get_images_from_folder(".")
        assert poster == "/test/poster.jpg"

    def test_build_hierarchy_from_paths(self, file_util):
        paths = ["/root/sub/file.mp4", "/root/sub/file2.mp4", "/root/sub2/file3.mp4"]
        root = "/root"
        items = file_util.build_hierarchy_from_paths(paths, root)

        # Check folders: /root/sub, /root/sub2
        # Check files: /root/sub/file.mp4, /root/sub/file2.mp4, /root/sub2/file3.mp4

        assert len(items) == 5
        folders = [item for item in items if item.is_dir]
        files = [item for item in items if item.is_file]

        assert len(folders) == 2
        assert len(files) == 3

        # Check sub
        sub = next(f for f in folders if f.name == "sub")
        assert sub.depth == 1

        # Check file
        f = next(f for f in files if f.name == "file.mp4")
        assert f.depth == 2


def test_validate_path_accepts_valid_paths():
    # Standard Windows paths with backslashes
    assert validate_path("C:\\Media\\Movies") == (True, "")
    # Standard Unix paths with forward slashes
    assert validate_path("/home/user/media") == (True, "")
    # Mixed slashes
    assert validate_path("C:/Media/Movies") == (True, "")
    # Path with spaces
    assert validate_path("C:\\My Videos") == (True, "")
    # Path with special characters
    assert validate_path("C:\\Media (2024)") == (True, "")
    # International Unicode paths
    assert validate_path("C:\\Médias\\Cinéma") == (True, "")
    assert validate_path("/媒体/動画") == (True, "")
    assert validate_path("/مكتبة/أفلام") == (True, "")


def test_validate_path_rejects_control_characters():
    # Null byte
    is_valid, msg = validate_path("C:\\Media\x00Movies")
    assert is_valid is False
    assert "invalid characters" in msg

    # Tab character
    is_valid, msg = validate_path("C:\\Media\tMovies")
    assert is_valid is False

    # Newline character
    is_valid, msg = validate_path("C:\\Media\nMovies")
    assert is_valid is False

    is_valid, _ = validate_path("C:\\Media\n")
    assert is_valid is False


def test_validate_path_rejects_empty():
    is_valid, msg = validate_path("")
    assert is_valid is False
    assert "cannot be empty" in msg


def test_validate_path_should_preserve_whitespace_only_relative_names():
    assert validate_path(" ") == (True, "")


def test_validate_path_allows_slashes_and_backslashes():
    # Unlike validate_name(), validate_path() allows slashes
    assert validate_path("path/to/folder") == (True, "")
    assert validate_path("path\\to\\folder") == (True, "")


def test_find_nfo_in_list_should_choose_the_same_file_for_any_input_order(tmp_path):
    file_util = FileUtil(MagicMock())
    files = ["extra.nfo", "tvshow.nfo", "movie.nfo"]

    selected = {
        file_util.find_nfo_in_list(str(tmp_path), order)
        for order in (files, list(reversed(files)), [files[1], files[0], files[2]])
    }

    assert selected == {(tmp_path / "movie.nfo").as_posix()}


def test_extract_year_from_path_should_match_adjacent_delimited_years():
    assert FileUtil.extract_year_from_path("Movie.2020.2021.mkv") == 2021
    assert FileUtil.extract_year_from_path("Film [1999] (2001).mkv") == 2001


def test_valid_path_pattern():
    # Valid patterns
    assert VALID_PATH_PATTERN.fullmatch("C:\\Media\\Movies")
    assert VALID_PATH_PATTERN.fullmatch("/home/user/media")
    assert VALID_PATH_PATTERN.fullmatch("C:/Media/Movies")
    assert VALID_PATH_PATTERN.fullmatch("/媒体/動画")
    assert VALID_PATH_PATTERN.fullmatch("C:\\Médias\\Cinéma")

    # Invalid patterns - control characters
    assert VALID_PATH_PATTERN.fullmatch("C:\\Media\x00Movies") is None
    assert VALID_PATH_PATTERN.fullmatch("") is None
