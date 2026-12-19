"""The status bubble shown while a task runs. It is hidden from screenshots and never takes focus."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..platforms import current
from . import theme


class Overlay(QWidget):
    pause_clicked = Signal()
    resume_clicked = Signal()
    stop_clicked = Signal()

    def __init__(self, pause_hint: str):
        super().__init__(
            None,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("DeskPilot status")
        self.setStyleSheet(theme.DARK_STYLESHEET)
        self._paused = False

        panel = QWidget(self)
        panel.setObjectName("panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(panel)

        self.title = QLabel("DeskPilot")
        self.title.setProperty("role", "status")
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setAccessibleName("What DeskPilot is doing")
        self.action = QLabel("")
        self.action.setProperty("role", "muted")
        self.action.setWordWrap(True)
        self.help = QLabel(f"Esc twice to stop · move the mouse to take over · {pause_hint} pauses")
        self.help.setProperty("role", "muted")
        self.help.setWordWrap(True)

        self.pause_button = QPushButton("Pause")
        self.pause_button.setAccessibleName("Pause DeskPilot")
        self.pause_button.clicked.connect(self._toggle)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setProperty("role", "danger")
        self.stop_button.setAccessibleName("Stop DeskPilot")
        self.stop_button.clicked.connect(self.stop_clicked.emit)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.pause_button)
        buttons.addWidget(self.stop_button)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        layout.addWidget(self.title)
        layout.addWidget(self.note)
        layout.addWidget(self.action)
        layout.addWidget(self.help)
        layout.addLayout(buttons)
        self.setFixedWidth(360)

        self._hide_timer = QTimer(self, singleShot=True, timeout=self.hide)

    def showEvent(self, event):
        super().showEvent(event)
        current().exclude_from_capture(int(self.winId()))
        self._place()

    def _place(self) -> None:
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 16, area.bottom() - self.height() - 16)

    def start(self, task: str) -> None:
        self._hide_timer.stop()
        self._paused = False
        self.title.setText("DeskPilot is working")
        self.note.setText(task)
        self.action.setText("")
        self.pause_button.setText("Pause")
        self.pause_button.setAccessibleName("Pause DeskPilot")
        self.pause_button.show()
        self.stop_button.show()
        self.help.show()
        self.show()
        self._place()

    def set_status(self, text: str) -> None:
        if not self._paused:
            self.title.setText(text)

    def set_note(self, text: str) -> None:
        self.note.setText(text if len(text) <= 280 else text[:277] + "…")
        self._place()

    def set_action(self, text: str) -> None:
        self.action.setText(text)

    def set_paused(self, paused: bool, reason: str = "") -> None:
        self._paused = paused
        self.title.setText("Paused — you have control" if paused else "DeskPilot is working")
        if paused and reason:
            self.action.setText(reason)
        self.pause_button.setText("Resume" if paused else "Pause")
        self.pause_button.setAccessibleName("Resume DeskPilot" if paused else "Pause DeskPilot")
        self._place()

    def finish(self, title: str, summary: str) -> None:
        self._paused = False
        self.title.setText(title)
        self.note.setText(summary)
        self.action.setText("")
        self.pause_button.hide()
        self.stop_button.hide()
        self.help.hide()
        self.show()
        self._place()
        self._hide_timer.start(12000)

    def _toggle(self) -> None:
        if self._paused:
            self.resume_clicked.emit()
        else:
            self.pause_clicked.emit()
