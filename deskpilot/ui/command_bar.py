"""The command bar: a floating text box opened with Ctrl+Alt+Space."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget

from ..platforms import current
from . import theme


class CommandBar(QWidget):
    submitted = Signal(str)
    voice_toggled = Signal(bool)  # True = start listening

    def __init__(self, hotkey_hint: str, voice_hint: str):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("DeskPilot — new task")
        self.setStyleSheet(theme.DARK_STYLESHEET)

        panel = QWidget(self)
        panel.setObjectName("panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)

        self.input = QLineEdit()
        self.input.setPlaceholderText("Tell DeskPilot what to do…")
        self.input.setAccessibleName("Task for DeskPilot")
        self.input.setAccessibleDescription("Describe what DeskPilot should do on your PC, then press Enter.")
        self.input.returnPressed.connect(self._submit)

        self.mic = QToolButton()
        self.mic.setIcon(theme.mic_icon())
        self.mic.setIconSize(QSize(18, 18))
        self.mic.setCheckable(True)
        self.mic.setAccessibleName("Speak a task")
        self.mic.setToolTip(f"Speak a task ({voice_hint})")
        self.mic.toggled.connect(self.voice_toggled.emit)

        self.run = QPushButton("Run")
        self.run.setProperty("role", "primary")
        self.run.setAccessibleName("Run task")
        self.run.clicked.connect(self._submit)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.input, 1)
        row.addWidget(self.mic)
        row.addWidget(self.run)

        self.hint = QLabel(f"{hotkey_hint} opens this bar · Esc closes it · while a task runs, press Esc twice to stop")
        self.hint.setProperty("role", "muted")
        self.hint.setWordWrap(True)

        self.status = QLabel("")
        self.status.setProperty("role", "status")
        self.status.setAccessibleName("Status")
        self.status.hide()

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(8)
        layout.addLayout(row)
        layout.addWidget(self.status)
        layout.addWidget(self.hint)

        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.hide)
        self.setFixedWidth(640)

    def open(self, text: str = "") -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        self.move(screen.center().x() - self.width() // 2, screen.top() + screen.height() // 4)
        if text:
            self.input.setText(text)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self.input.selectAll()

    def showEvent(self, event):
        super().showEvent(event)
        current().exclude_from_capture(int(self.winId()))

    def set_listening(self, listening: bool, message: str = "") -> None:
        self.mic.blockSignals(True)
        self.mic.setChecked(listening)
        self.mic.blockSignals(False)
        self.set_status(message or ("Listening… release to finish" if listening else ""))

    def set_status(self, message: str) -> None:
        self.status.setText(message)
        self.status.setVisible(bool(message))
        self.adjustSize()

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.set_status("")
            self.hide()
            self.submitted.emit(text)
