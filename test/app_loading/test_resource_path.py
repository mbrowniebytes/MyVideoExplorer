from __future__ import annotations

from pathlib import Path

from MyVideoExplorer.utils.filesystem import file_util
from MyVideoExplorer.utils.filesystem.file_util import FileUtil


def test_get_resource_path_from_other_working_directory_should_find_asset(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)

    resource_path = Path(FileUtil.get_resource_path("asset/app.png"))

    assert resource_path == Path(__file__).resolve().parents[2] / "asset/app.png"
    assert resource_path.is_file()


def test_get_resource_path_should_prefer_pyinstaller_bundle(monkeypatch, tmp_path):
    bundled_asset = tmp_path / "asset" / "app.png"
    bundled_asset.parent.mkdir()
    bundled_asset.write_bytes(b"bundle asset")
    monkeypatch.setattr(file_util.sys, "_MEIPASS", str(tmp_path), raising=False)

    assert Path(FileUtil.get_resource_path("asset/app.png")) == bundled_asset
