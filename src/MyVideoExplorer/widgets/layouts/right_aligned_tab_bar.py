from __future__ import annotations

from PySide6.QtCore import QSize, QTimer
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QTabBar, QWidget


class RightAlignedTabBar(QTabBar):
    """
    A custom QTabBar implementation designed to support right-aligned tab layouts.
    This component is intended to be used within a QTabWidget or a custom layout
    where tab positioning needs to be controlled.
    """

    def __init__(
        self, parent: QWidget | None = None, spacer_index: int | None = None
    ) -> None:
        super().__init__(parent)
        self._layout_in_progress = False
        # Hide the built-in scroll/arrows since tabs fit for the current UI
        try:
            # setUsesScrollButtons may not exist in all Qt bindings, guard it
            self.setUsesScrollButtons(False)
        except AttributeError:
            pass
        self.setExpanding(False)
        self._spacer_index = spacer_index
        self._spacer_tab_state: tuple[int, bool] | None = None

    def setSpacerIndex(self, index: int) -> None:
        if self._spacer_index != index:
            self._restore_spacer_tab_state()
            self._spacer_index = index
            self.updateGeometry()
            self.update()
            self._refresh_spacer_geometry()

        spacer_index = self._resolved_spacer_index()
        if spacer_index is not None:
            if (
                self._spacer_tab_state is not None
                and self._spacer_tab_state[0] != spacer_index
            ):
                self._restore_spacer_tab_state()
            if self._spacer_tab_state is None:
                self._spacer_tab_state = (
                    spacer_index,
                    self.isTabEnabled(spacer_index),
                )
            self.setTabEnabled(spacer_index, False)

    def _restore_spacer_tab_state(self) -> None:
        if self._spacer_tab_state is None:
            return
        index, was_enabled = self._spacer_tab_state
        if 0 <= index < self.count():
            self.setTabEnabled(index, was_enabled)
        self._spacer_tab_state = None

    def tabSizeHint(self, index: int) -> QSize:
        """
        Returns the size hint for the tab at the given index.

        Args:
            index: The index of the tab.

         Returns:
             QSize: The recommended size for the tab.
        """

        size = super().tabSizeHint(index)

        spacer_idx = self._resolved_spacer_index()
        if index == spacer_idx:
            if not self._layout_in_progress:
                return QSize(0, size.height())
            other_tabs_width = sum(
                QTabBar.tabSizeHint(self, tab_index).width()
                for tab_index in range(self.count())
                if tab_index != spacer_idx and self.isTabVisible(tab_index)
            )
            available_width = self.width()
            parent = self.parentWidget()
            if available_width <= 0 and parent is not None:
                available_width = parent.width()
            return QSize(max(0, available_width - other_tabs_width), size.height())
        return size

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._layout_in_progress = True
        try:
            super().resizeEvent(event)
        finally:
            self._layout_in_progress = False
        if self._resolved_spacer_index() is not None:
            QTimer.singleShot(0, self, self._expand_to_available_width)

    def _refresh_spacer_geometry(self) -> None:
        if self._resolved_spacer_index() is None:
            return
        if self.width() > 0:
            size = self.size()
            self.resize(size.width() + 1, size.height())
            self.resize(size)
        QTimer.singleShot(0, self, self._expand_to_available_width)

    def _expand_to_available_width(self) -> None:
        parent = self.parentWidget()
        if parent is None or self._resolved_spacer_index() is None:
            return
        available_width = parent.contentsRect().width()
        if self.width() != available_width:
            self.setGeometry(self.x(), self.y(), available_width, self.height())

    def _resolved_spacer_index(self) -> int | None:
        """Resolve explicit and default spacer positions against current tabs."""
        count = self.count()
        spacer_index = self._spacer_index
        if spacer_index is None:
            if count < 2:
                return None
            spacer_index = count - 2
        elif spacer_index < 0:
            spacer_index += count
        return spacer_index if 0 <= spacer_index < count else None
