"""Confirmation, settings and session-log windows."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import claude_auth, local_models
from ..chatgpt_auth import ChatGPTAuth
from ..config import (
    COORDINATE_MODES,
    DEFAULT_LOCAL_MODEL,
    DEFAULT_LOCAL_URL,
    DEFAULT_OPENAI_MODEL,
    MODES,
    OPENAI_AUTH_MODES,
    PROVIDERS,
    SCREENSHOT_SIZES,
    WHISPER_MODELS,
    Settings,
    get_api_key,
    set_api_key,
)
from ..local_models import OLLAMA_DOWNLOAD_URL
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
    """Provider choice and setup (free local model, Claude, ChatGPT), plus general options.

    Sign-in, model checks and downloads run on background threads and report back through
    the _status signal, so the window stays responsive.
    """

    _status = Signal(object, str)

    def __init__(self, settings: Settings, hotkey_labels: dict[str, str], parent: QWidget | None = None):
        super().__init__(parent, Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("DeskPilot settings")
        self.setWindowIcon(theme.app_icon())
        self.setStyleSheet(theme.LIGHT_DIALOG_STYLESHEET)
        self.setMinimumWidth(560)
        self.settings = settings
        self._status.connect(lambda label, text: label.setText(text))

        self.provider = QComboBox()
        self.provider.setAccessibleName("AI provider")
        for key, label in PROVIDERS.items():
            self.provider.addItem(label, key)
        self.provider.setCurrentIndex(list(PROVIDERS).index(settings.provider))
        self.provider.currentIndexChanged.connect(self._provider_changed)

        self.local_box = self._local_group(settings)
        self.claude_box = self._claude_group(settings)
        self.openai_box = self._openai_group(settings)
        general = self._general_group(settings, hotkey_labels)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setProperty("role", "primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        top = QFormLayout()
        top.addRow("Use", self.provider)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.local_box)
        layout.addWidget(self.claude_box)
        layout.addWidget(self.openai_box)
        layout.addWidget(general)
        layout.addWidget(buttons)
        self._provider_changed()
        self._refresh_sign_in_status()

    # ---- groups -----------------------------------------------------------------------
    def _local_group(self, s: Settings) -> QGroupBox:
        box = QGroupBox("Local model (free)")
        intro = _label("Runs a vision model on this PC with Ollama. Free, private and offline, but slower and less "
                       "reliable than Claude or ChatGPT. Needs about 8 GB of memory for the default model.")
        self.local_url = QLineEdit(s.local_url)
        self.local_url.setAccessibleName("Ollama address")
        self.local_model = QLineEdit(s.local_model)
        self.local_model.setAccessibleName("Local model name")
        self.local_coords = QComboBox()
        self.local_coords.setAccessibleName("How the model gives screen positions")
        for key, label in COORDINATE_MODES.items():
            self.local_coords.addItem(label, key)
        self.local_coords.setCurrentIndex(list(COORDINATE_MODES).index(s.local_coordinates))
        self.local_status = _label("", live=True)
        check = QPushButton("Check")
        check.setAccessibleName("Check that Ollama and the model are ready")
        check.clicked.connect(self._check_local)
        download = QPushButton("Download model")
        download.clicked.connect(self._download_model)
        get = QPushButton("Get Ollama")
        get.setAccessibleName("Open the Ollama download page")
        get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(OLLAMA_DOWNLOAD_URL)))
        form = QFormLayout(box)
        form.addRow(intro)
        form.addRow("Ollama address", self.local_url)
        form.addRow("Model", self.local_model)
        form.addRow("Positions", self.local_coords)
        form.addRow(_row(check, download, get))
        form.addRow(self.local_status)
        return box

    def _claude_group(self, s: Settings) -> QGroupBox:
        box = QGroupBox("Claude")
        self.claude_status = _label("", live=True)
        sign_in = QPushButton("Sign in with browser")
        sign_in.setProperty("role", "primary")
        sign_in.setAccessibleName("Sign in to Claude with your browser")
        sign_in.clicked.connect(self._claude_sign_in)
        sign_out = QPushButton("Sign out")
        sign_out.setAccessibleName("Sign out of Claude")
        sign_out.clicked.connect(self._claude_sign_out)
        browser_help = _label("Signs in to your Claude Console account with Anthropic's <code>ant</code> tool. "
                              "Usage is billed to that account.")
        self.claude_key, self.clear_claude_key = self._key_field("claude", "Claude API key", "sk-ant-…")
        self.mode = QComboBox()
        self.mode.setAccessibleName("Claude mode")
        for key, spec in MODES.items():
            self.mode.addItem(spec.label, key)
        self.mode.setCurrentIndex(list(MODES).index(s.mode))
        self.turbo = QCheckBox("Turbo: Claude Opus fast mode (up to 2.5× faster, 2× the price)")
        self.turbo.setChecked(s.turbo)
        form = QFormLayout(box)
        form.addRow(_row(sign_in, sign_out))
        form.addRow(self.claude_status)
        form.addRow(browser_help)
        form.addRow("Or API key", self.claude_key)
        form.addRow("", self.clear_claude_key)
        form.addRow("Mode", self.mode)
        form.addRow("", self.turbo)
        return box

    def _openai_group(self, s: Settings) -> QGroupBox:
        box = QGroupBox("ChatGPT")
        self.openai_auth = QComboBox()
        self.openai_auth.setAccessibleName("How to connect to ChatGPT")
        for key, label in OPENAI_AUTH_MODES.items():
            self.openai_auth.addItem(label, key)
        self.openai_auth.setCurrentIndex(list(OPENAI_AUTH_MODES).index(s.openai_auth))
        self.openai_auth.currentIndexChanged.connect(self._provider_changed)
        self.chatgpt_status = _label("", live=True)
        self.chatgpt_sign_in = QPushButton("Sign in with ChatGPT")
        self.chatgpt_sign_in.setProperty("role", "primary")
        self.chatgpt_sign_in.clicked.connect(self._chatgpt_sign_in)
        self.chatgpt_sign_out = QPushButton("Sign out")
        self.chatgpt_sign_out.setAccessibleName("Sign out of ChatGPT")
        self.chatgpt_sign_out.clicked.connect(self._chatgpt_sign_out)
        self.chatgpt_help = _label("Uses your ChatGPT Plus or Pro plan, within the limit OpenAI sets for each app. "
                                   "OpenAI's own computer tool isn't available on plans, so DeskPilot uses its own tools.")
        self.openai_key, self.clear_openai_key = self._key_field("openai", "OpenAI API key", "sk-…")
        self.openai_model = QLineEdit(s.openai_model)
        self.openai_model.setAccessibleName("ChatGPT model")
        self.openai_model.setPlaceholderText(DEFAULT_OPENAI_MODEL)
        form = QFormLayout(box)
        form.addRow("Connect with", self.openai_auth)
        form.addRow(_row(self.chatgpt_sign_in, self.chatgpt_sign_out))
        form.addRow(self.chatgpt_status)
        form.addRow(self.chatgpt_help)
        form.addRow("API key", self.openai_key)
        form.addRow("", self.clear_openai_key)
        form.addRow("Model", self.openai_model)
        return box

    def _general_group(self, s: Settings, hotkey_labels: dict[str, str]) -> QGroupBox:
        box = QGroupBox("General")
        self.confirm = QCheckBox("Ask before clicking buttons like Send, Delete or Buy (recommended)")
        self.confirm.setChecked(s.confirm_risky)
        self.max_steps = QSpinBox()
        self.max_steps.setAccessibleName("Maximum steps per task")
        self.max_steps.setRange(5, 300)
        self.max_steps.setValue(s.max_steps)
        self.shot_size = QComboBox()
        self.shot_size.setAccessibleName("Screenshot width")
        for size in SCREENSHOT_SIZES:
            self.shot_size.addItem(f"{size} px (long edge)", size)
        self.shot_size.setCurrentIndex(SCREENSHOT_SIZES.index(s.screenshot_long_edge))
        voice_ok = VoiceInput.available()
        self.voice = QCheckBox(f"Push-to-talk ({hotkey_labels['voice']})")
        self.voice.setChecked(s.voice_enabled and voice_ok)
        self.voice.setEnabled(voice_ok)
        self.auto_submit = QCheckBox("Run spoken tasks straight away")
        self.auto_submit.setChecked(s.voice_auto_submit)
        self.speak = QCheckBox("Read the result aloud")
        self.speak.setChecked(s.speak_replies)
        self.whisper = QComboBox()
        self.whisper.setAccessibleName("Speech recognition model")
        for name in WHISPER_MODELS:
            self.whisper.addItem(name, name)
        self.whisper.setCurrentIndex(WHISPER_MODELS.index(s.whisper_model))
        shortcuts = _label(
            f"New task: <b>{hotkey_labels['command']}</b> · Speak: <b>{hotkey_labels['voice']}</b> · "
            f"Pause/resume: <b>{hotkey_labels['pause']}</b> · Stop: <b>Esc twice</b>")
        form = QFormLayout(box)
        form.addRow("", self.confirm)
        form.addRow("Max steps", self.max_steps)
        form.addRow("Screenshots", self.shot_size)
        form.addRow("Voice", self.voice)
        if not voice_ok:
            form.addRow("", _label("Voice needs extra packages: <code>pip install deskpilot[voice]</code>"))
        form.addRow("", self.auto_submit)
        form.addRow("", self.speak)
        form.addRow("Speech model", self.whisper)
        form.addRow("Shortcuts", shortcuts)
        return box

    # ---- helpers ------------------------------------------------------------------------
    def _key_field(self, provider: str, accessible_name: str, placeholder: str) -> tuple[QLineEdit, QCheckBox]:
        field = QLineEdit()
        field.setEchoMode(QLineEdit.Password)
        field.setAccessibleName(accessible_name)
        field.setPlaceholderText("Saved in Windows Credential Manager" if get_api_key(provider) else placeholder)
        clear = QCheckBox("Remove the saved key")
        clear.setAccessibleName(f"Remove the saved {accessible_name}")
        return field, clear

    def _provider_changed(self) -> None:
        provider = self.provider.currentData()
        self.local_box.setVisible(provider == "local")
        self.claude_box.setVisible(provider == "claude")
        self.openai_box.setVisible(provider == "openai")
        chatgpt = self.openai_auth.currentData() == "chatgpt"
        for widget in (self.chatgpt_sign_in, self.chatgpt_sign_out, self.chatgpt_status, self.chatgpt_help):
            widget.setVisible(chatgpt)
        self.openai_key.setEnabled(not chatgpt)
        self.clear_openai_key.setEnabled(not chatgpt)
        self.adjustSize()

    def _background(self, label: QLabel, work) -> None:
        def run():
            try:
                message = work(lambda text: self._status.emit(label, text))
            except Exception as exc:  # every failure here is shown to the user
                message = str(exc) or type(exc).__name__
            if message:
                self._status.emit(label, message)

        threading.Thread(target=run, daemon=True).start()

    def _refresh_sign_in_status(self) -> None:
        self.claude_status.setText("Signed in with your browser." if claude_auth.is_signed_in()
                                   else "Not signed in with the browser.")
        session = ChatGPTAuth(self.settings.chatgpt_host_id).session
        if session.signed_in and session.plan_enabled:
            who = f" as {session.email}" if session.email else ""
            self.chatgpt_status.setText(f"Signed in to ChatGPT{who}.")
        elif session.signed_in:
            self.chatgpt_status.setText("Signed in, but your plan didn't allow app usage.")
        else:
            self.chatgpt_status.setText("Not signed in.")

    # ---- actions --------------------------------------------------------------------------
    def _check_local(self) -> None:
        url, model = self.local_url.text().strip().rstrip("/"), self.local_model.text().strip()
        self.local_status.setText("Checking…")
        self._background(self.local_status, lambda progress: local_models.check(url, model))

    def _download_model(self) -> None:
        url, model = self.local_url.text().strip().rstrip("/"), self.local_model.text().strip()
        self.local_status.setText(f"Starting the download of {model}…")
        self._background(self.local_status, lambda progress: local_models.pull(url, model, progress))

    def _claude_sign_in(self) -> None:
        self.claude_status.setText("Looking for Anthropic's ant tool…")

        def work(progress):
            ant = claude_auth.find_ant()
            if not ant:
                return ("Anthropic's ant tool isn't installed. Download the Windows zip from "
                        f"{claude_auth.RELEASES_URL}, put ant.exe on your PATH, then click Sign in again. "
                        "Or paste an API key below.")
            progress("A console window opened: approve DeskPilot in the browser tab. "
                     "If the window asks for a code, paste it there (not here).")
            process = claude_auth.start_sign_in(ant)
            process.wait()
            return ("Signed in with your browser." if claude_auth.is_signed_in()
                    else "Sign-in didn't finish. Try again.")

        self._background(self.claude_status, work)

    def _claude_sign_out(self) -> None:
        def work(progress):
            ant = claude_auth.find_ant()
            if not ant:
                return "Anthropic's ant tool isn't installed, so there's no browser sign-in to remove."
            claude_auth.sign_out(ant)
            return "Signed out." if not claude_auth.is_signed_in() else "Couldn't sign out. Try `ant auth logout`."

        self._background(self.claude_status, work)

    def _chatgpt_sign_in(self) -> None:
        self.chatgpt_status.setText("Opening your browser… approve DeskPilot there.")

        def work(progress):
            session = ChatGPTAuth(self.settings.chatgpt_host_id).sign_in()
            who = f" as {session.email}" if session.email else ""
            return f"Signed in to ChatGPT{who}."

        self._background(self.chatgpt_status, work)

    def _chatgpt_sign_out(self) -> None:
        def work(progress):
            ChatGPTAuth(self.settings.chatgpt_host_id).sign_out()
            return "Signed out of ChatGPT."

        self._background(self.chatgpt_status, work)

    def apply(self) -> Settings:
        s = self.settings
        s.provider = self.provider.currentData()
        s.local_url = self.local_url.text().strip().rstrip("/") or DEFAULT_LOCAL_URL
        s.local_model = self.local_model.text().strip() or DEFAULT_LOCAL_MODEL
        s.local_coordinates = self.local_coords.currentData()
        s.openai_auth = self.openai_auth.currentData()
        s.openai_model = self.openai_model.text().strip() or DEFAULT_OPENAI_MODEL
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
        for provider, field, clear in (("claude", self.claude_key, self.clear_claude_key),
                                       ("openai", self.openai_key, self.clear_openai_key)):
            key = field.text().strip()
            if clear.isChecked():
                set_api_key(provider, None)
            elif key:
                set_api_key(provider, key)
        return s


def _label(text: str, live: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    if live:
        label.setAccessibleName("Status")
    return label


def _row(*widgets: QWidget) -> QWidget:
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        layout.addWidget(widget)
    layout.addStretch(1)
    return row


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
