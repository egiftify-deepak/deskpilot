"""Confirmation, settings and session-log windows."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import MODES, SCREENSHOT_SIZES, WHISPER_MODELS, Settings, get_api_key, set_api_key
from ..voice import VoiceInput
from . import theme


class ConfirmDialog(QDialog):
    """Asks before a consequential action. Deny is the default button."""

    def __init__(self, summary: str, parent: QWidget | None = None):
        super().__init__(parent, Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("DeskPilot — allow this action?")
        self.setWindowIcon(theme.app_icon())
        self.setStyleSheet(theme.LIGHT_DIALOG_STYLESHEET)
        self.setMinimumWidth(420)

        heading = QLabel("<b>DeskPilot wants to:</b>")
        message = QLabel(summary)
        message.setWordWrap(True)
        message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        message.setAccessibleName("Action to approve")
        note = QLabel("Nothing happens until you choose. Check the details on screen first.")
        note.setWordWrap(True)

        self.deny = QPushButton("Don't allow")
        self.deny.setAccessibleName("Don't allow this action")
        self.allow = QPushButton("Allow")
        self.allow.setProperty("role", "primary")
        self.allow.setAccessibleName("Allow this action")
        self.deny.setDefault(True)
        self.deny.clicked.connect(self.reject)
        self.allow.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.deny)
        buttons.addWidget(self.allow)

        layout = QVBoxLayout(self)
        layout.addWidget(heading)
        layout.addWidget(message)
        layout.addWidget(note)
        layout.addLayout(buttons)

    def showEvent(self, event):
        super().showEvent(event)
        self.raise_()
        self.activateWindow()
        self.deny.setFocus()


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, hotkey_labels: dict[str, str], parent: QWidget | None = None):
        super().__init__(parent, Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("DeskPilot settings")
        self.setWindowIcon(theme.app_icon())
        self.setStyleSheet(theme.LIGHT_DIALOG_STYLESHEET)
        self.setMinimumWidth(520)
        self.settings = settings

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setAccessibleName("Anthropic API key")
        stored = get_api_key()
        self.api_key.setPlaceholderText("Saved" if stored else "sk-ant-…")
        key_help = QLabel(
            "Saved in Windows Credential Manager, never in a file. Leave empty to keep the saved key, "
            "or to use ANTHROPIC_API_KEY / <code>ant auth login</code>."
        )
        key_help.setWordWrap(True)
        self.clear_key = QCheckBox("Remove the saved key")

        self.mode = QComboBox()
        self.mode.setAccessibleName("Mode")
        for key, spec in MODES.items():
            self.mode.addItem(spec.label, key)
        self.mode.setCurrentIndex(list(MODES).index(settings.mode))

        self.turbo = QCheckBox("Turbo: Opus fast mode (up to 2.5× faster, 2× the price)")
        self.turbo.setChecked(settings.turbo)

        self.confirm = QCheckBox("Ask before clicking buttons like Send, Delete or Buy (recommended)")
        self.confirm.setChecked(settings.confirm_risky)

        self.max_steps = QSpinBox()
        self.max_steps.setAccessibleName("Maximum steps per task")
        self.max_steps.setRange(5, 300)
        self.max_steps.setValue(settings.max_steps)

        self.shot_size = QComboBox()
        self.shot_size.setAccessibleName("Screenshot width")
        for size in SCREENSHOT_SIZES:
            self.shot_size.addItem(f"{size} px (long edge)", size)
        self.shot_size.setCurrentIndex(SCREENSHOT_SIZES.index(settings.screenshot_long_edge))

        voice_ok = VoiceInput.available()
        self.voice = QCheckBox(f"Push-to-talk ({hotkey_labels['voice']})")
        self.voice.setChecked(settings.voice_enabled and voice_ok)
        self.voice.setEnabled(voice_ok)
        self.auto_submit = QCheckBox("Run spoken tasks straight away")
        self.auto_submit.setChecked(settings.voice_auto_submit)
        self.speak = QCheckBox("Read the result aloud")
        self.speak.setChecked(settings.speak_replies)
        self.whisper = QComboBox()
        self.whisper.setAccessibleName("Speech recognition model")
        for name in WHISPER_MODELS:
            self.whisper.addItem(name, name)
        self.whisper.setCurrentIndex(WHISPER_MODELS.index(settings.whisper_model))
        voice_note = QLabel("" if voice_ok else "Voice needs extra packages: <code>pip install deskpilot[voice]</code>")
        voice_note.setWordWrap(True)

        shortcuts = QLabel(
            f"New task: <b>{hotkey_labels['command']}</b> · Speak: <b>{hotkey_labels['voice']}</b> · "
            f"Pause/resume: <b>{hotkey_labels['pause']}</b> · Stop: <b>Esc twice</b>"
        )
        shortcuts.setWordWrap(True)

        form = QFormLayout()
        form.addRow("API key", self.api_key)
        form.addRow("", key_help)
        form.addRow("", self.clear_key)
        form.addRow("Mode", self.mode)
        form.addRow("", self.turbo)
        form.addRow("", self.confirm)
        form.addRow("Max steps", self.max_steps)
        form.addRow("Screenshots", self.shot_size)
        form.addRow("Voice", self.voice)
        form.addRow("", self.auto_submit)
        form.addRow("", self.speak)
        form.addRow("Speech model", self.whisper)
        form.addRow("", voice_note)
        form.addRow("Shortcuts", shortcuts)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setProperty("role", "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def apply(self) -> Settings:
        s = self.settings
        s.mode = self.mode.currentData()
        s.turbo = self.turbo.isChecked()
        s.confirm_risky = self.confirm.isChecked()
        s.max_steps = self.max_steps.value()
        s.screenshot_long_edge = self.shot_size.currentData()
        s.voice_enabled = self.voice.isChecked()
        s.voice_auto_submit = self.auto_submit.isChecked()
        s.speak_replies = self.speak.isChecked()
        s.whisper_model = self.whisper.currentData()
        s.save()
        key = self.api_key.text().strip()
        if self.clear_key.isChecked():
            set_api_key(None)
        elif key:
            set_api_key(key)
        return s


class LogWindow(QWidget):
    """What DeskPilot did, this session only (nothing is saved to disk)."""

    def __init__(self):
        super().__init__(None, Qt.Window)
        self.setWindowTitle("DeskPilot — session log")
        self.setWindowIcon(theme.app_icon())
        self.resize(640, 480)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setAccessibleName("Session log")
        clear = QPushButton("Clear")
        clear.clicked.connect(self.text.clear)
        layout = QVBoxLayout(self)
        layout.addWidget(self.text)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(clear)
        layout.addLayout(row)

    def append(self, line: str) -> None:
        self.text.appendPlainText(line)
