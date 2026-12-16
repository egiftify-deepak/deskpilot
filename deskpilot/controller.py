"""Connects the tray, command bar, overlay, hotkeys, voice and the agent thread."""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QSystemTrayIcon

from . import winapi
from .agent import Agent, AnthropicTransport, RunResult
from .config import Settings, get_api_key, has_credentials
from .control import RunControl
from .executor import ComputerExecutor
from .hotkeys import DEFAULT_LABELS, VK_P, VK_SPACE, VK_V, Hotkey, HotkeyThread
from .input_control import InputController
from .safety import ActionGuard, SafetyMonitor
from .screen import Screen
from .uia import UIAInspector
from .ui import theme
from .ui.command_bar import CommandBar
from .ui.dialogs import ConfirmDialog, LogWindow, SettingsDialog
from .ui.overlay import Overlay
from .voice import VoiceInput, VoiceUnavailable, speak

log = logging.getLogger(__name__)

_FINISH_TITLES = {
    "done": "Done",
    "stopped": "Stopped",
    "refused": "Claude declined this task",
    "step_limit": "Step limit reached",
    "error": "Something went wrong",
}


class _Listener:
    """Called from the agent thread; forwards to the UI thread through Qt signals."""

    def __init__(self, controller: "Controller", control: RunControl):
        self._c = controller
        self._control = control

    def on_status(self, text: str) -> None:
        self._c.status_sig.emit(text)

    def on_note(self, text: str) -> None:
        self._c.note_sig.emit(text)

    def on_action(self, text: str) -> None:
        self._c.action_sig.emit(text)

    def ask_confirmation(self, summary: str) -> bool:
        event = threading.Event()
        self._c._confirm_event = event
        self._c._confirm_result = False
        self._c.confirm_sig.emit(summary)
        while not event.wait(0.1):
            if self._control.stopped:
                return False
        return self._c._confirm_result

    def hand_over(self, instructions: str) -> None:
        self._c.handover_sig.emit(instructions)


class Controller(QObject):
    status_sig = Signal(str)
    note_sig = Signal(str)
    action_sig = Signal(str)
    confirm_sig = Signal(str)
    handover_sig = Signal(str)
    control_sig = Signal(str, str)
    finished_sig = Signal(object)
    show_bar_sig = Signal()
    voice_start_sig = Signal()
    voice_stop_sig = Signal()
    toggle_pause_sig = Signal()
    transcript_sig = Signal(str, str)

    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = Settings.load()
        self.control: RunControl | None = None
        self.worker: threading.Thread | None = None
        self._confirm_event: threading.Event | None = None
        self._confirm_result = False
        self._transcribing = False

        self.bar = CommandBar(DEFAULT_LABELS["command"], DEFAULT_LABELS["voice"])
        self.overlay = Overlay(DEFAULT_LABELS["pause"])
        self.log_window = LogWindow()
        self.voice = VoiceInput(self.settings.whisper_model)

        self.tray = QSystemTrayIcon(theme.app_icon(), self)
        self.tray.setToolTip(f"DeskPilot — {DEFAULT_LABELS['command']} for a new task")
        menu = QMenu()
        menu.addAction("New task…", self.open_bar)
        self.stop_action = menu.addAction("Stop task", self.stop_task)
        self.stop_action.setEnabled(False)
        menu.addSeparator()
        menu.addAction("Session log", self._show_log)
        menu.addAction("Settings…", self.open_settings)
        menu.addSeparator()
        menu.addAction("Quit DeskPilot", self.quit)
        self.tray.setContextMenu(menu)
        self._menu = menu
        self.tray.activated.connect(self._tray_activated)

        self.bar.submitted.connect(self.start_task)
        self.bar.voice_toggled.connect(lambda on: self._voice_start() if on else self._voice_stop())
        self.overlay.pause_clicked.connect(lambda: self.control and self.control.pause("Paused."))
        self.overlay.resume_clicked.connect(lambda: self.control and self.control.resume())
        self.overlay.stop_clicked.connect(self.stop_task)

        self.status_sig.connect(self.overlay.set_status)
        self.note_sig.connect(self._on_note)
        self.action_sig.connect(self._on_action)
        self.confirm_sig.connect(self._on_confirm)
        self.handover_sig.connect(self._on_handover)
        self.control_sig.connect(self._on_control)
        self.finished_sig.connect(self._on_finished)
        self.show_bar_sig.connect(self.open_bar)
        self.voice_start_sig.connect(self._voice_start)
        self.voice_stop_sig.connect(self._voice_stop)
        self.toggle_pause_sig.connect(lambda: self.control and self.control.toggle_pause())
        self.transcript_sig.connect(self._on_transcript)

        mods = winapi.MOD_CONTROL | winapi.MOD_ALT
        self.hotkeys = HotkeyThread([
            Hotkey(DEFAULT_LABELS["command"], mods, VK_SPACE, self.show_bar_sig.emit),
            Hotkey(DEFAULT_LABELS["voice"], mods, VK_V, self.voice_start_sig.emit, self.voice_stop_sig.emit),
            Hotkey(DEFAULT_LABELS["pause"], mods, VK_P, self.toggle_pause_sig.emit),
        ])

    # ---- lifecycle -------------------------------------------------------------
    def start(self) -> None:
        self.tray.show()
        self.hotkeys.start()
        if self.hotkeys.failed:
            self.tray.showMessage("DeskPilot", "Another app already uses: " + ", ".join(self.hotkeys.failed)
                                  + ". Use the tray icon instead.", QSystemTrayIcon.Warning)
        else:
            self.tray.showMessage("DeskPilot is ready", f"Press {DEFAULT_LABELS['command']} and tell it what to do.")
        if self.settings.voice_enabled and VoiceInput.available():
            self.voice.preload()
        if not has_credentials():
            self.open_settings(first_run=True)

    def quit(self) -> None:
        self.stop_task()
        self.hotkeys.stop()
        self.tray.hide()
        self.app.quit()

    @property
    def running(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    # ---- tasks -----------------------------------------------------------------
    def open_bar(self) -> None:
        if self.running:
            self.tray.showMessage("DeskPilot", "A task is running. Stop it first (Esc twice).")
            return
        self.bar.open()

    def start_task(self, task: str) -> None:
        if self.running:
            return
        self.control = RunControl()
        control = self.control
        control.on_change = lambda event, reason: self.control_sig.emit(event, reason or "")
        self.log_window.append(f"\n▶ {task}")
        self.overlay.start(task)
        self.stop_action.setEnabled(True)
        self.worker = threading.Thread(target=self._run_task, args=(task, control), name="deskpilot-agent", daemon=True)
        self.worker.start()

    def stop_task(self) -> None:
        if self.control:
            self.control.stop()

    def _run_task(self, task: str, control: RunControl) -> None:
        monitor = SafetyMonitor(control)
        monitor.start()
        try:
            import uiautomation

            with uiautomation.UIAutomationInitializerInThread():
                result = self._run_agent(task, control)
        except Exception as exc:
            log.exception("Task failed")
            result = RunResult(status="error", summary=str(exc))
        finally:
            monitor.stop()
        self.finished_sig.emit(result)

    def _run_agent(self, task: str, control: RunControl) -> RunResult:
        import anthropic

        screen = Screen(self.settings.screenshot_long_edge)
        screen.refresh_geometry()
        executor = ComputerExecutor(screen, InputController(), control)
        inspector = UIAInspector()
        guard = ActionGuard(inspector.element_at, inspector.focused_element,
                            lambda x, y: screen.geometry.to_physical(x, y))
        agent = Agent(
            transport=AnthropicTransport(get_api_key()),
            settings=self.settings,
            executor=executor,
            control=control,
            listener=_Listener(self, control),
            inspector=inspector,
            guard=guard,
        )
        try:
            return agent.run(task)
        except anthropic.AuthenticationError:
            return RunResult("error", "The API key was rejected. Add a valid key in Settings.")
        except anthropic.PermissionDeniedError as exc:
            return RunResult("error", f"This API key can't use that model: {_api_message(exc)}")
        except anthropic.RateLimitError:
            return RunResult("error", "Rate limit reached. Wait a minute and try again.")
        except anthropic.BadRequestError as exc:
            return RunResult("error", f"The API rejected the request: {_api_message(exc)}")
        except anthropic.APIStatusError as exc:
            return RunResult("error", f"API error {exc.status_code}: {_api_message(exc)}")
        except anthropic.APIConnectionError:
            return RunResult("error", "Couldn't reach the Claude API. Check your internet connection.")
        except TypeError as exc:
            if "api_key" in str(exc) or "authentication" in str(exc).lower():
                return RunResult("error", "No API key found. Add one in Settings.")
            raise

    # ---- slots (UI thread) ---------------------------------------------------------
    def _on_note(self, text: str) -> None:
        self.overlay.set_note(text)
        self.log_window.append(f"  {text}")

    def _on_action(self, text: str) -> None:
        self.overlay.set_action(text)
        self.log_window.append(f"    · {text}")

    def _on_confirm(self, summary: str) -> None:
        self.log_window.append(f"  ? Asked: {summary}")
        dialog = ConfirmDialog(summary)
        approved = dialog.exec() == QDialog.Accepted
        self.log_window.append("    → allowed" if approved else "    → not allowed")
        self._confirm_result = approved
        if self._confirm_event:
            self._confirm_event.set()

    def _on_handover(self, instructions: str) -> None:
        self.log_window.append(f"  ✋ Your turn: {instructions}")
        self.tray.showMessage("DeskPilot needs you", instructions + " Then click Resume.")

    def _on_control(self, event: str, reason: str) -> None:
        if event == "paused":
            self.overlay.set_paused(True, reason)
            self.tray.setIcon(theme.app_icon(paused=True))
        elif event == "resumed":
            self.overlay.set_paused(False)
            self.tray.setIcon(theme.app_icon())
        elif event == "stopped":
            self.overlay.set_status("Stopping…")

    def _on_finished(self, result: RunResult) -> None:
        self.worker = None
        self.stop_action.setEnabled(False)
        self.tray.setIcon(theme.app_icon())
        title = _FINISH_TITLES.get(result.status, "Finished")
        self.overlay.finish(title, result.summary)
        self.log_window.append(
            f"■ {title}: {result.summary}  ({result.steps} steps, {result.actions} actions, "
            f"{result.input_tokens:,} input / {result.output_tokens:,} output tokens)"
        )
        if self.settings.speak_replies and result.summary:
            speak(result.summary)

    # ---- voice -------------------------------------------------------------------
    def _voice_start(self) -> None:
        if self.running or self._transcribing:
            return
        if not self.settings.voice_enabled:
            self.bar.open()
            self.bar.set_listening(False, "Voice is off. Turn it on in Settings (tray icon → Settings).")
            return
        self.bar.open()
        try:
            self.voice.model_name = self.settings.whisper_model
            self.voice.start()
            self.bar.set_listening(True)
        except VoiceUnavailable as exc:
            self.bar.set_listening(False, str(exc))

    def _voice_stop(self) -> None:
        if not self.voice.recording:
            return
        self._transcribing = True
        self.bar.set_listening(False, "Transcribing…")

        def work():
            try:
                text, error = self.voice.stop_and_transcribe(), ""
            except Exception as exc:
                text, error = "", f"Speech recognition failed: {exc}"
            self.transcript_sig.emit(text, error)

        threading.Thread(target=work, name="deskpilot-transcribe", daemon=True).start()

    def _on_transcript(self, text: str, error: str) -> None:
        self._transcribing = False
        if error:
            self.bar.set_status(error)
        elif not text:
            self.bar.set_status("Didn't catch that. Hold the shortcut and try again.")
        elif self.settings.voice_auto_submit:
            self.bar.hide()
            self.start_task(text)
        else:
            self.bar.open(text)
            self.bar.set_status("Press Enter to run.")

    # ---- windows -------------------------------------------------------------------
    def open_settings(self, first_run: bool = False) -> None:
        dialog = SettingsDialog(self.settings, DEFAULT_LABELS)
        if first_run:
            dialog.setWindowTitle("Welcome to DeskPilot — add your Anthropic API key")
        if dialog.exec() == QDialog.Accepted:
            self.settings = dialog.apply()
            if self.settings.voice_enabled and VoiceInput.available():
                self.voice.model_name = self.settings.whisper_model
                self.voice.preload()

    def _show_log(self) -> None:
        self.log_window.show()
        self.log_window.raise_()
        self.log_window.activateWindow()

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_bar()


def _api_message(exc) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return str(exc)
