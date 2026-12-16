"""Safety: a confirmation guard for consequential actions, and the takeover/abort hooks.

The model is told to call ask_user_confirmation before consequential actions. The
guard here is a second, independent check on the client: before a click or Enter
lands on a control whose name looks consequential ("Send", "Delete", "Buy now"...),
the user is asked first.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable

from . import winapi
from .control import RunControl

log = logging.getLogger(__name__)

_RISKY = re.compile(
    r"\b("
    r"send|send now|reply all|forward|delete|delete all|remove|erase|discard|trash|"
    r"buy|buy now|purchase|pay|pay now|checkout|check out|place order|order now|complete order|"
    r"submit|post|publish|tweet|share|transfer|wire|withdraw|donate|"
    r"uninstall|install|format|empty recycle bin|factory reset|reset|"
    r"sign out|log out|deactivate|close account|unsubscribe|subscribe|"
    r"agree|accept|i agree|confirm|approve|authorize|grant"
    r")\b",
    re.IGNORECASE,
)

# Key combos that are consequential wherever focus is.
_RISKY_COMBOS = {
    "shift+delete": "Permanently delete the selected item (Shift+Delete)",
    "ctrl+return": "Send or submit (Ctrl+Enter)",
    "ctrl+enter": "Send or submit (Ctrl+Enter)",
    "alt+s": "Send (Alt+S)",
}

_CLICKS = {"left_click", "double_click", "triple_click"}


def is_risky_label(name: str | None) -> bool:
    return bool(name and _RISKY.search(name))


@dataclass(frozen=True)
class ElementInfo:
    name: str
    control_type: str


class ActionGuard:
    """Decides whether a computer action needs the user's OK before it runs."""

    def __init__(
        self,
        element_at: Callable[[int, int], ElementInfo | None],
        focused_element: Callable[[], ElementInfo | None],
        to_physical: Callable[[float, float], tuple[int, int]],
    ):
        self._element_at = element_at
        self._focused = focused_element
        self._to_physical = to_physical

    def check(self, name: str, inp: dict) -> str | None:
        """A sentence describing the action if it needs confirmation, else None."""
        if name in _CLICKS and isinstance(inp.get("coordinate"), (list, tuple)):
            px, py = self._to_physical(*inp["coordinate"][:2])
            element = self._safe(lambda: self._element_at(px, py))
            if element and is_risky_label(element.name):
                return f"Click “{element.name}” ({_friendly(element.control_type)})"
            return None
        if name == "key":
            combo = str(inp.get("text", "")).lower().replace(" ", "")
            if combo in _RISKY_COMBOS:
                return _RISKY_COMBOS[combo]
            if combo in ("return", "enter", "kp_enter", "space"):
                element = self._safe(self._focused)
                if element and element.control_type in ("ButtonControl", "MenuItemControl", "HyperlinkControl") \
                        and is_risky_label(element.name):
                    return f"Press Enter on “{element.name}” ({_friendly(element.control_type)})"
            if combo in ("delete", "del"):
                element = self._safe(self._focused)
                if element and element.control_type in ("ListItemControl", "TreeItemControl", "DataItemControl"):
                    return f"Delete the selected item “{element.name}”"
        return None

    @staticmethod
    def _safe(fn):
        try:
            return fn()
        except Exception as exc:  # UI Automation can fail on any window
            log.debug("UI Automation lookup failed: %s", exc)
            return None


def _friendly(control_type: str) -> str:
    return control_type.replace("Control", "").lower() or "control"


class SafetyMonitor:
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
