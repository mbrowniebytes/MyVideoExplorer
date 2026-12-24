from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFontDatabase

from MyVideoExplorer.utils.filesystem.file_util import FileUtil
from MyVideoExplorer.utils.logging.log_util import LogUtil


class FontUtil:
    def __init__(self, log_util: LogUtil, file_util: FileUtil) -> None:
        self.log_util = log_util
        self.file_util = file_util

        self.log_util.debug(f"__init__ {self.__class__.__name__}")

    def load_custom_fonts(self) -> None:
        """Loads all .ttf and .otf fonts from the specified directory."""
        path_to_fonts = self.file_util.get_resource_path("asset/fonts")
        fonts_dir = Path(path_to_fonts)
        if not fonts_dir.exists():
            self.log_util.error(f"Font directory not found: {fonts_dir}")
            return

        self.log_util.debug(f"Loading fonts from: {fonts_dir}")

        font_files = sorted(
            (
                font_file
                for font_file in fonts_dir.iterdir()
                if font_file.is_file()
                and font_file.suffix.lower() in {".ttf", ".otf"}
            ),
            key=lambda font_file: font_file.name.casefold(),
        )
        loaded_fonts: list[str] = []
        for font_file in font_files:
            if QFontDatabase.addApplicationFont(str(font_file)) != -1:
                loaded_fonts.append(font_file.name)

        if loaded_fonts:
            self.log_util.debug(f"Using font: {loaded_fonts[0]}")
        else:
            self.log_util.debug(f"No custom fonts found in {fonts_dir}")
