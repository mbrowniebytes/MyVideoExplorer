from __future__ import annotations

import os

from MyVideoExplorer.utils.filesystem.file_util_model import FileUtilModel
from MyVideoExplorer.utils.filesystem.folder_hierarchy import (
    build_folder_rows,
    merge_folder_rows,
)


def test_build_folder_rows_marks_ancestors_open_and_excludes_root():
    items = build_folder_rows(
        "C:\\Movies\\TV\\Show\\Season 1\\episode.mkv",
        "C:/Movies",
    )

    assert [
        (item.full_path, item.name, item.depth, item.icon_name) for item in items
    ] == [
        ("C:/Movies/TV", "TV", 0, "fa6s.folder-open"),
        ("C:/Movies/TV/Show", "Show", 1, "fa6s.folder-open"),
        ("C:/Movies/TV/Show/Season 1", "Season 1", 2, None),
    ]


def test_build_folder_rows_rejects_paths_outside_root():
    assert build_folder_rows("/media/movies-extra/Film/film.mkv", "/media/movies") == []


def test_build_folder_rows_uses_platform_aware_component_containment():
    assert build_folder_rows("/media/SS/Film/movie.mkv", "/media/ß") == []
    assert [
        item.full_path
        for item in build_folder_rows(
            "C:/Media/Movies/Film/movie.mkv", "c:\\media\\movies"
        )
    ] == ["C:/Media/Movies/Film"]


def test_build_folder_rows_omits_root_for_root_level_files():
    assert build_folder_rows("/media/movies/film.mkv", "/media/movies") == []


def test_merge_folder_rows_should_use_host_path_case_semantics():
    items = []
    folders_by_path = {}
    merge_folder_rows(
        items,
        folders_by_path,
        [
            FileUtilModel("dir", "Film", "/media/Film"),
            FileUtilModel("dir", "film", "/media/film"),
        ],
    )

    expected = ["/media/Film"] if os.name == "nt" else ["/media/Film", "/media/film"]
    assert [item.full_path for item in items] == expected
