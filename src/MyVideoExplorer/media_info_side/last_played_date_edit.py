from __future__ import annotations

from PySide6.QtCore import QDate, QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QDateEdit, QMenu, QWidget

from MyVideoExplorer.lang.lang_en import LangEn


class LastPlayedDateEdit(QDateEdit):
    """Date edit that opens on its selected date, or today when unset."""

    def __init__(
        self, parent: QWidget | None = None, lang: LangEn | None = None
    ) -> None:
        super().__init__(parent)
        self.lang = lang or LangEn()
        self.setCalendarPopup(True)
        self.calendarWidget().installEventFilter(self)
        self.setToolTip(self.lang.ui.media_info_side.clear_date_tooltip)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.calendarWidget() and event.type() == QEvent.Type.Show:
            QTimer.singleShot(0, self._set_calendar_popup_date)
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.setDate(self.minimumDate())
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = self._build_context_menu()
        clear_action = menu.actions()[0]
        if menu.exec(event.globalPos()) == clear_action:
            self.setDate(self.minimumDate())

    def _build_context_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(self.lang.ui.media_info_side.clear_date)
        return menu

    def _set_calendar_popup_date(self) -> None:
        calendar = self.calendarWidget()
        popup_date = (
            self.date() if self.date() > self.minimumDate() else QDate.currentDate()
        )
        calendar.blockSignals(True)
        calendar.setSelectedDate(popup_date)
        calendar.setCurrentPage(popup_date.year(), popup_date.month())
        calendar.blockSignals(False)
