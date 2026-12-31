from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

from MyVideoExplorer.app.signal_flow import SignalFlow
from MyVideoExplorer.app.signal_payload import SignalPayload
from MyVideoExplorer.theme.themable_mixin import ThemableMixin
from MyVideoExplorer.theme.theme import APP_THEME
from MyVideoExplorer.utils.logging.log_util import LogUtil
from MyVideoExplorer.utils.ui.ui_utils import UIUtils


class SettingsBaseTab(QWidget, ThemableMixin):
    """Base class for settings tabs to provide standard signaling and save button behavior."""

    changed = Signal(object)
    saved = Signal(object)

    def __init__(
        self, log_util: LogUtil | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.log_util = log_util
        self._ui_utils = UIUtils()
        self.is_dirty: bool = False
        self._save_all_in_progress: bool = False
        self.save_btn: QPushButton | None = None
        self.reset_btn: QPushButton | None = None

    def _on_setting_changed(self) -> None:
        """Emit change signal when a setting is modified."""
        payload = SignalPayload(
            data=None,
            sender=self.__class__.__name__,
            name="Setting Changed",
            description="Emitted when a setting is changed in the tab.",
            flow=SignalFlow.USER_INPUT,
        )
        self.changed.emit(payload)
        self.highlight_save_button()

    def _build_reset_button(
        self, label: str, callback: Callable[[], None]
    ) -> QPushButton:
        self.reset_btn = QPushButton(label, parent=self)
        self.reset_btn.setStyleSheet(APP_THEME.button_qss())
        self.reset_btn.clicked.connect(callback)
        self.reset_btn.setEnabled(False)
        return self.reset_btn

    def reset_settings(self) -> None:
        """Reset settings for this tab."""
        raise NotImplementedError("Subclasses must implement reset_settings")

    def apply_theme(self) -> None:
        super().apply_theme()
        font = QFont(APP_THEME.font_family, APP_THEME.font_size)
        self.setFont(font)
        # Custom logic for highlight state
        if self.save_btn:
            if self.is_dirty:
                self.save_btn.setStyleSheet(
                    APP_THEME.button_qss() + APP_THEME.button_highlight_qss()
                )
            else:
                self.save_btn.setStyleSheet(APP_THEME.button_qss())

    def highlight_save_button(self) -> None:
        """Update save button style and text to indicate unsaved changes."""
        if self.save_btn:
            self.is_dirty = True
            self.save_btn.setStyleSheet(
                APP_THEME.button_qss() + APP_THEME.button_highlight_qss()
            )
            # Ensure only one indicator suffix is present
            text = self.save_btn.text().removesuffix(" *") + " *"
            self.save_btn.setText(text)

        if self.reset_btn:
            self.reset_btn.setEnabled(True)

    def reset_save_button(self) -> None:
        """Reset save button style and text to default state."""
        if self.save_btn:
            self.is_dirty = False
            self.save_btn.setStyleSheet(APP_THEME.button_qss())
            text = self.save_btn.text().removesuffix(" *")
            self.save_btn.setText(text)

        if self.reset_btn:
            self.reset_btn.setEnabled(False)

    def _save_with_feedback(self, save: Callable[[], None]) -> bool:
        """Keep the tab dirty and explain persistence failures to the user."""
        try:
            save()
        except OSError as error:
            self._show_save_failure(error)
            return False
        return True

    def _show_save_failure(self, error: Exception) -> None:
        """Log and display persistence failures without clearing the draft."""
        if self.log_util is not None:
            self.log_util.error(f"Failed to save {self.__class__.__name__}: {error}")
        lang = getattr(self, "lang", None)
        settings_strings = getattr(getattr(lang, "ui", None), "settings", None)
        title = getattr(settings_strings, "save_failed_title", "Settings Save Failed")
        message_key = (
            "save_failed_partial" if self._save_all_in_progress else "save_failed"
        )
        message = getattr(
            settings_strings,
            message_key,
            "Unable to save settings: {error}",
        )
        QMessageBox.critical(self, title, message.format(error=error))
