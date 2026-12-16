"""Global hotkeys through RegisterHotKey (no always-on keyboard hook)."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

from . import winapi

log = logging.getLogger(__name__)

VK_SPACE = 0x20
VK_V = 0x56
VK_P = 0x50


@dataclass
class Hotkey:
    label: str
    modifiers: int
    vk: int
    on_press: Callable[[], None]
    # For push-to-talk: called when the main key is released.
    on_release: Callable[[], None] | None = None


DEFAULT_LABELS = {
    "command": "Ctrl+Alt+Space",
    "voice": "Ctrl+Alt+V (hold)",
    "pause": "Ctrl+Alt+P",
}


class HotkeyThread:
    def __init__(self, hotkeys: list[Hotkey]):
        self._hotkeys = hotkeys
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self.failed: list[str] = []

    def start(self) -> None:
        if not winapi.IS_WINDOWS:
            return
        self._thread = threading.Thread(target=self._run, name="deskpilot-hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(2)

    def stop(self) -> None:
        if self._thread_id:
            winapi.user32.PostThreadMessageW(self._thread_id, winapi.WM_QUIT, 0, 0)

    def _run(self) -> None:
        user32 = winapi.user32
        self._thread_id = winapi.kernel32.GetCurrentThreadId()
        registered = []
        for index, hotkey in enumerate(self._hotkeys, start=1):
            if user32.RegisterHotKey(None, index, hotkey.modifiers | winapi.MOD_NOREPEAT, hotkey.vk):
                registered.append(index)
            else:
                self.failed.append(hotkey.label)
                log.warning("Hotkey %s is in use by another app", hotkey.label)
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message != winapi.WM_HOTKEY:
                    continue
                index = int(msg.wParam)
                if not 1 <= index <= len(self._hotkeys):
                    continue
                hotkey = self._hotkeys[index - 1]
                self._safe(hotkey.on_press)
                if hotkey.on_release:
                    # RegisterHotKey reports only the press; poll for the release.
                    while winapi.key_is_down(hotkey.vk):
                        time.sleep(0.03)
                    self._safe(hotkey.on_release)
        finally:
            for index in registered:
                user32.UnregisterHotKey(None, index)

    @staticmethod
    def _safe(fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:
            log.exception("Hotkey handler failed")
