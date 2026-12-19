"""The HotkeyService for Windows: global shortcuts through RegisterHotKey (no always-on keyboard hook)."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes
from typing import Callable

from ... import keys
from ..base import Hotkey
from . import winapi

log = logging.getLogger(__name__)

_MOD_FLAGS = {
    keys.VK_CONTROL: winapi.MOD_CONTROL, 0xA2: winapi.MOD_CONTROL, 0xA3: winapi.MOD_CONTROL,
    keys.VK_MENU: winapi.MOD_ALT, 0xA4: winapi.MOD_ALT, 0xA5: winapi.MOD_ALT,
    keys.VK_SHIFT: winapi.MOD_SHIFT, 0xA0: winapi.MOD_SHIFT, 0xA1: winapi.MOD_SHIFT,
    keys.VK_LWIN: winapi.MOD_WIN, 0x5C: winapi.MOD_WIN,
}


def split_combo(combo: str) -> tuple[int, int]:
    """'ctrl+alt+space' -> (MOD_CONTROL | MOD_ALT, VK_SPACE): RegisterHotKey's modifiers and key."""
    modifiers, main = 0, []
    for vk in keys.parse_combo(combo):
        if vk in _MOD_FLAGS:
            modifiers |= _MOD_FLAGS[vk]
        else:
            main.append(vk)
    if len(main) != 1:
        raise ValueError(f"A hotkey needs exactly one key besides the modifiers, got {combo!r}")
    return modifiers, main[0]


class HotkeyThread:
    def __init__(self, hotkeys: list[Hotkey]):
        self._hotkeys = hotkeys
        self._keys = [split_combo(hotkey.combo) for hotkey in hotkeys]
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
        for index, (hotkey, (modifiers, vk)) in enumerate(zip(self._hotkeys, self._keys), start=1):
            if user32.RegisterHotKey(None, index, modifiers | winapi.MOD_NOREPEAT, vk):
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
                hotkey, vk = self._hotkeys[index - 1], self._keys[index - 1][1]
                self._safe(hotkey.on_press)
                if hotkey.on_release:
                    # RegisterHotKey reports only the press; poll for the release.
                    while winapi.key_is_down(vk):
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
