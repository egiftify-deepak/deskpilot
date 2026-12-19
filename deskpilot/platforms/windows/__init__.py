"""DeskPilot's Platform for Windows 10 and 11."""

from __future__ import annotations

from ..base import Hotkey, Platform


class WindowsPlatform(Platform):
    name = "Windows"
    hotkeys_spec = {
        "command": ("ctrl+alt+space", "Ctrl+Alt+Space"),
        "voice": ("ctrl+alt+v", "Ctrl+Alt+V (hold)"),
        "pause": ("ctrl+alt+p", "Ctrl+Alt+P"),
    }

    def prepare_process(self) -> None:
        from . import winapi

        winapi.enable_dpi_awareness()  # physical pixels everywhere, so screenshots and clicks line up

    def worker_context(self):
        import uiautomation

        return uiautomation.UIAutomationInitializerInThread()

    def inputs(self):
        from .inputs import InputController

        return InputController()

    def inspector(self):
        from .uia import UIAInspector

        return UIAInspector()

    def input_monitor(self, control):
        from .monitor import HookMonitor

        return HookMonitor(control)

    def hotkeys(self, hotkeys: list[Hotkey]):
        from .hotkeys import HotkeyThread

        return HotkeyThread(hotkeys)

    def screen_source(self):
        from .capture import MssScreenSource

        return MssScreenSource()

    def exclude_from_capture(self, window_id: int) -> None:
        from . import winapi

        winapi.exclude_from_capture(window_id)

    def protect(self, data: bytes, description: str) -> bytes:
        from . import dpapi

        return dpapi.protect(data, description)

    def unprotect(self, data: bytes) -> bytes:
        from . import dpapi

        return dpapi.unprotect(data)

    def key_for_char(self, ch: str) -> tuple[int, bool] | None:
        from . import winapi

        return winapi.vk_for_char(ch)
