from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

from PySide6.QtGui import QFontDatabase

from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.font_util import FontUtil


def test_load_custom_fonts_when_ttf_and_otf_files_exist_should_register_both_in_name_order(
    tmp_path: Path, monkeypatch
) -> None:
    fonts_dir = tmp_path / "fonts"
    fonts_dir.mkdir()
    (fonts_dir / "Zulu.ttf").touch()
    (fonts_dir / "Alpha.otf").touch()
    (fonts_dir / "Ignored.woff").touch()

    registered_fonts: list[str] = []

    def register_font(font_path: str) -> int:
        registered_fonts.append(Path(font_path).name)
        return 0

    monkeypatch.setattr(QFontDatabase, "addApplicationFont", register_font)
    file_util = Mock(spec=FileUtil)
    file_util.get_resource_path.return_value = str(fonts_dir)

    FontUtil(Mock(spec=LogUtil), file_util).load_custom_fonts()

    assert registered_fonts == ["Alpha.otf", "Zulu.ttf"]
