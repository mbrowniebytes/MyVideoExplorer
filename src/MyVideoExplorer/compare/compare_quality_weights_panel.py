from __future__ import annotations

from collections.abc import Mapping

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from MyVideoExplorer.lang.lang_en import LangEn
from MyVideoExplorer.theme.theme import APP_THEME


class CompareQualityWeightsPanel(QGroupBox):
    """Present and edit the quality weights used by media comparison."""

    weight_changed = Signal(str, int)

    def __init__(
        self, lang: LangEn, weights: Mapping[str, int], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.lang = lang
        self._weights = dict(weights)
        self.weight_controls: dict[str, QSpinBox] = {}
        self.weight_labels: dict[str, QLabel] = {}
        self._expanded = False
        self._build_ui()

    def _build_ui(self) -> None:
        media_strings = self.lang.ui.settings.media
        section_layout = QVBoxLayout(self)
        section_layout.setContentsMargins(6, 4, 6, 4)
        section_layout.setSpacing(4)
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)
        self.title_label = QLabel(media_strings.compare_weights_group, self)
        compact_label_style = f"font-size: {max(1, APP_THEME.font_size - 1)}px;"
        header_layout.addWidget(self.title_label)
        header_layout.addStretch()

        self.help_icon = QLabel("?", self)
        self.help_icon.setStyleSheet(APP_THEME.help_icon_label_qss())
        self.help_icon.setFixedSize(16, 16)
        self.help_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.help_icon.setToolTip(media_strings.compare_weights_help)
        self.help_icon.setAccessibleName(
            media_strings.compare_weights_help_accessible_name
        )
        header_layout.addWidget(self.help_icon)

        self.toggle_button = QToolButton(self)
        self.toggle_button.setObjectName("compare_weights_toggle")
        self.toggle_button.setCheckable(True)
        self.toggle_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.toggle_button.setAutoRaise(True)
        self.toggle_button.setIconSize(QSize(16, 16))
        self.toggle_button.setFixedSize(28, 28)
        self.toggle_button.toggled.connect(self._on_toggled)
        header_layout.addWidget(self.toggle_button)
        section_layout.addLayout(header_layout)

        self.content = QWidget(self)
        controls_layout = QHBoxLayout(self.content)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(6)
        labels = {
            "bitrate": media_strings.compare_weight_bitrate,
            "audio_channels": media_strings.compare_weight_audio_channels,
            "resolution": media_strings.compare_weight_resolution,
            "codec": media_strings.compare_weight_codec,
            "file_size": media_strings.compare_weight_file_size,
            "subtitles": media_strings.compare_weight_subtitles,
        }
        for key, label in sorted(labels.items(), key=lambda item: item[1].casefold()):
            control_group = QWidget(self.content)
            control_layout = QVBoxLayout(control_group)
            control_layout.setContentsMargins(0, 0, 0, 0)
            control_layout.setSpacing(2)
            weight_label = QLabel(label, control_group)
            weight_label.setStyleSheet(compact_label_style)
            self.weight_labels[key] = weight_label
            weight_spinbox = QSpinBox(control_group)
            weight_spinbox.setRange(0, 100)
            weight_spinbox.setMaximumWidth(90)
            weight_spinbox.setValue(self._weights[key])
            weight_spinbox.valueChanged.connect(
                lambda value, weight_key=key: self.weight_changed.emit(
                    weight_key, value
                )
            )
            self.weight_controls[key] = weight_spinbox
            control_layout.addWidget(weight_label)
            control_layout.addWidget(weight_spinbox)
            controls_layout.addWidget(control_group)

        section_layout.addWidget(self.content)
        self.set_expanded(False)

    def _on_toggled(self, collapsed: bool) -> None:
        self._expanded = not collapsed
        self.content.setVisible(not collapsed)
        self._update_toggle(collapsed)

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self.content.setVisible(expanded)
        collapsed = not expanded
        self.toggle_button.blockSignals(True)
        self.toggle_button.setChecked(collapsed)
        self.toggle_button.blockSignals(False)
        self._update_toggle(collapsed)

    def set_weights(self, weights: Mapping[str, int]) -> None:
        self._weights = dict(weights)
        for key, spinbox in self.weight_controls.items():
            spinbox.blockSignals(True)
            spinbox.setValue(self._weights[key])
            spinbox.blockSignals(False)

    def _update_toggle(self, collapsed: bool) -> None:
        icon = "fa6s.chevron-down" if collapsed else "fa6s.chevron-up"
        action = (
            self.lang.ui.settings.media.compare_weights_expand
            if collapsed
            else self.lang.ui.settings.media.compare_weights_collapse
        )
        self.toggle_button.setIcon(APP_THEME.icon(icon, color=APP_THEME.text_color))
        self.toggle_button.setToolTip(action)
        self.toggle_button.setAccessibleName(action)

    def apply_theme(self) -> None:
        compact_label_style = f"font-size: {max(1, APP_THEME.font_size - 1)}px;"
        self.title_label.setStyleSheet(
            APP_THEME.secondary_label_qss() + f"\nQLabel {{ {compact_label_style} }}"
        )
        self.help_icon.setStyleSheet(APP_THEME.help_icon_label_qss())
        for weight_label in self.weight_labels.values():
            weight_label.setStyleSheet(compact_label_style)

        toggle_button_style = APP_THEME.toggle_button_qss(
            self.toggle_button.objectName()
        )
        toggle_button_style += """
            QToolButton#compare_weights_toggle:hover,
            QToolButton#compare_weights_toggle:checked:hover,
            QToolButton#compare_weights_toggle:pressed {
                background: transparent;
                border: none;
            }
        """
        self.toggle_button.setStyleSheet(toggle_button_style)
