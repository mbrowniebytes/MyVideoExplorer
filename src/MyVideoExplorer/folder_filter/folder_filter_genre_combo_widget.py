from __future__ import annotations

from PySide6.QtCore import Signal

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.widgets.combo_boxes.select_combo_box import SelectComboBox


class GenreComboWidget(SelectComboBox):
    genre_changed = Signal(object)

    def __init__(self, genres: list[str], parent=None):
        super().__init__(parent)
        self.genres = genres
        self.addItem("-none-")
        for genre in self.genres:
            self.addItem(genre)

        self.currentTextChanged.connect(self._on_genre_changed)

    def _on_genre_changed(self, genre: str):
        payload = SignalPayload(
            data=genre,
            sender=self.__class__.__name__,
            name="Genre Changed",
            description="Emitted when the genre changes in GenreComboWidget.",
            flow=SignalFlow.USER_INPUT,
        )
        self.genre_changed.emit(payload)
