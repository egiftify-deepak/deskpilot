"""The operating-system layer: one Platform per supported OS (see base.py).

Shared code calls current() and never imports a platform package itself, so a platform's
modules load only on that platform.
"""

from __future__ import annotations

import sys
from functools import lru_cache

from .base import Hotkey, Monitor, Platform, UnsupportedPlatform

__all__ = ["IS_MAC", "IS_WINDOWS", "Hotkey", "Monitor", "Platform", "UnsupportedPlatform", "current"]

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


@lru_cache(maxsize=1)
def current() -> Platform:
    """The Platform for this computer. Raises UnsupportedPlatform on any other OS."""
    if IS_WINDOWS:
        from .windows import WindowsPlatform

        return WindowsPlatform()
    raise UnsupportedPlatform("DeskPilot runs on Windows 10 and 11. macOS support is in progress.")
