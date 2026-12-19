import subprocess
import sys

import pytest
from PIL import Image

from deskpilot import keys
from deskpilot.platforms import IS_WINDOWS, Monitor, Platform, UnsupportedPlatform
from deskpilot.screen import Screen

SHARED_MODULES = [
    "deskpilot.agent", "deskpilot.openai_agent", "deskpilot.function_agent", "deskpilot.factory",
    "deskpilot.executor", "deskpilot.screen", "deskpilot.elements", "deskpilot.safety", "deskpilot.keys",
    "deskpilot.config", "deskpilot.control", "deskpilot.chatgpt_auth", "deskpilot.claude_auth",
    "deskpilot.local_models", "deskpilot.voice", "deskpilot.controller", "deskpilot.app", "deskpilot.__main__",
]


def test_shared_modules_load_no_platform_code():
    """Importing the shared code must not load any OS-specific module: that's what lets the
    same code run on macOS. OS code is reached only through platforms.current()."""
    script = (
        "import sys\n"
        f"for name in {SHARED_MODULES!r}:\n"
        "    __import__(name)\n"
        "loaded = sorted(m for m in sys.modules if m.startswith('deskpilot.platforms.')"
        " and m not in ('deskpilot.platforms.base',))\n"
        "print(loaded)\n"
        "assert not loaded, loaded\n"
        "assert 'uiautomation' not in sys.modules and 'ctypes.wintypes' not in sys.modules\n"
    )
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


class FakeSource:
    def __init__(self, width=2560, height=1440):
        self.monitor = Monitor(0, 0, width, height)
        self.grabs = []

    def primary_monitor(self):
        return self.monitor

    def grab(self, left, top, width, height):
        self.grabs.append((left, top, width, height))
        return Image.new("RGB", (width, height), "white")


def test_screen_captures_through_the_platform_source():
    source = FakeSource()
    screen = Screen(1280, source)
    shot = screen.capture()
    assert (shot.width, shot.height) == (1280, 720)
    assert source.grabs == [(0, 0, 2560, 1440)]
    assert screen.geometry.to_physical(640, 360) == (1280, 720)


def test_screen_zoom_grabs_the_physical_region():
    source = FakeSource()
    screen = Screen(1280, source)
    screen.refresh_geometry()
    shot = screen.zoom([100, 50, 300, 150])
    assert source.grabs == [(200, 100, 400, 200)]
    assert (shot.width, shot.height) == (400, 200)


def test_keys_fall_back_to_us_layout_without_a_platform(monkeypatch):
    def unsupported():
        raise UnsupportedPlatform("no")

    monkeypatch.setattr("deskpilot.platforms.current", unsupported)
    assert keys.parse_combo("ctrl+;") == [keys.VK_CONTROL, 0xBA]


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows implementation")
class TestWindows:
    def test_platform_is_complete(self):
        from deskpilot.platforms import current

        platform = current()
        assert isinstance(platform, Platform)  # every abstract method is implemented
        assert platform.hotkey_labels == {"command": "Ctrl+Alt+Space", "voice": "Ctrl+Alt+V (hold)",
                                          "pause": "Ctrl+Alt+P"}

    def test_hotkey_combos_become_register_hotkey_arguments(self):
        from deskpilot.platforms.windows import winapi
        from deskpilot.platforms.windows.hotkeys import split_combo

        assert split_combo("ctrl+alt+space") == (winapi.MOD_CONTROL | winapi.MOD_ALT, 0x20)
        assert split_combo("ctrl+alt+v") == (winapi.MOD_CONTROL | winapi.MOD_ALT, 0x56)
        assert split_combo("shift+super+f5") == (winapi.MOD_SHIFT | winapi.MOD_WIN, 0x74)
        with pytest.raises(ValueError):
            split_combo("ctrl+alt")

    def test_every_hotkey_in_the_spec_parses(self):
        from deskpilot.platforms import current
        from deskpilot.platforms.windows.hotkeys import split_combo

        for combo, _label in current().hotkeys_spec.values():
            split_combo(combo)
