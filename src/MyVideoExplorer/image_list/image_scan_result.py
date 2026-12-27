from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PySide6.QtGui import QImage


@dataclass(slots=True)
class ImageScanResult:
    images: list[str]
    poster_path: str | None
    selected_image_path: str | None
    image_data: QImage | None
    nfo: dict[str, Any] | None
