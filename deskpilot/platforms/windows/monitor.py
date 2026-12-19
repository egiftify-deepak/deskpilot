"""The InputMonitor for Windows: low-level keyboard and mouse hooks."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes

from ...control import RunControl
from . import winapi

log = logging.getLogger(__name__)


class HookMonitor:
    """Low-level keyboard and mouse hooks, installed only while a task runs.

    - Escape pressed twice within 0.6 s (by the user) stops the run.
    - Any other user keystroke, click, wheel or mouse movement pauses it.
    Input DeskPilot injects carries DESKPILOT_TAG and is ignored.
    """

    DOUBLE_ESC_SECONDS = 0.6
    MOVE_THRESHOLD_PX = 8

    def __init__(self, control: RunControl):
        self._control = control
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._last_esc = 0.0
        self._last_pos: tuple[int, int] | None = None
        self._user_travel = 0
        self._kb_proc = None
        self._mouse_proc = None

    def start(self) -> None:
        if not winapi.IS_WINDOWS or self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="deskpilot-hooks", daemon=True)
        self._thread.start()
        self._ready.wait(2)

    def stop(self) -> None:
        if self._thread and self._thread_id:
            winapi.user32.PostThreadMessageW(self._thread_id, winapi.WM_QUIT, 0, 0)
            self._thread.join(2)
        self._thread = None
        self._thread_id = 0

    # Hook callbacks must return fast: Windows silently drops slow hooks.
    def _on_key(self, n_code, w_param, l_param):
        if n_code >= 0 and w_param in (winapi.WM_KEYDOWN, winapi.WM_SYSKEYDOWN):
            info = ctypes.cast(l_param, ctypes.POINTER(winapi.KBDLLHOOKSTRUCT)).contents
            if info.dwExtraInfo != winapi.DESKPILOT_TAG:
                if info.vkCode == 0x1B:  # Escape
                    now = time.monotonic()
                    if now - self._last_esc <= self.DOUBLE_ESC_SECONDS:
                        self._control.stop()
                    else:
                        self._control.user_took_over("pressed Escape (press it again to stop)")
                    self._last_esc = now
                elif info.vkCode not in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5):
                    self._control.user_took_over("used the keyboard")
        return winapi.user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _on_mouse(self, n_code, w_param, l_param):
        if n_code >= 0:
            info = ctypes.cast(l_param, ctypes.POINTER(winapi.MSLLHOOKSTRUCT)).contents
            pos = (info.pt.x, info.pt.y)
            last = self._last_pos or pos
            self._last_pos = pos
            if info.dwExtraInfo != winapi.DESKPILOT_TAG:
                if w_param == winapi.WM_MOUSEMOVE:
                    # Add up the user's own movement so sensor jitter doesn't count.
                    self._user_travel += abs(pos[0] - last[0]) + abs(pos[1] - last[1])
                    if self._user_travel >= self.MOVE_THRESHOLD_PX:
                        self._user_travel = 0
                        self._control.user_took_over("moved the mouse")
                elif w_param in (winapi.WM_LBUTTONDOWN, winapi.WM_RBUTTONDOWN, winapi.WM_MBUTTONDOWN,
                                 winapi.WM_MOUSEWHEEL):
                    self._control.user_took_over("used the mouse")
            else:
                self._user_travel = 0
        return winapi.user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _run(self) -> None:
        user32, kernel32 = winapi.user32, winapi.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        self._last_pos = winapi.get_cursor_pos()
        self._kb_proc = winapi.HOOKPROC(self._on_key)
        self._mouse_proc = winapi.HOOKPROC(self._on_mouse)
        module = kernel32.GetModuleHandleW(None)
        kb_hook = user32.SetWindowsHookExW(winapi.WH_KEYBOARD_LL, self._kb_proc, module, 0)
        mouse_hook = user32.SetWindowsHookExW(winapi.WH_MOUSE_LL, self._mouse_proc, module, 0)
        if not kb_hook or not mouse_hook:
            log.error("Could not install input hooks (error %s)", ctypes.get_last_error())
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            if kb_hook:
                user32.UnhookWindowsHookEx(kb_hook)
            if mouse_hook:
                user32.UnhookWindowsHookEx(mouse_hook)
