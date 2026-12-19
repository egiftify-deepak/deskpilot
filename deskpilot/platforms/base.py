"""What DeskPilot needs from the operating system.

Shared code (the agents, the safety guard, the UI) talks to the OS only through a Platform. Each
supported OS has a package next to this file that implements it.

Conventions every implementation follows, so the shared code stays the same everywhere:

- Coordinates are physical pixels of the desktop, the space Screen.capture() works in. An
  implementation whose OS works in another unit (macOS points) converts at its edge.
- Keys are Windows virtual-key codes, as keys.parse_combo() returns them. Each implementation
  translates them to its own key codes.
- Control types use UI Automation's names (ButtonControl, EditControl, MenuItemControl, ...).
  Each implementation maps its own roles onto them, so the safety guard and the model see one
  vocabulary.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Protocol

if TYPE_CHECKING:
    from PIL.Image import Image

    from ..control import RunControl
    from ..elements import UIElement
    from ..safety import ElementInfo


class UnsupportedPlatform(RuntimeError):
    """DeskPilot has no implementation for this operating system (a user-facing message)."""


@dataclass(frozen=True)
class Monitor:
    left: int
    top: int
    width: int
    height: int


@dataclass
class Hotkey:
    label: str            # shown to the user, e.g. "Ctrl+Alt+Space"
    combo: str            # a keys.parse_combo() combo, e.g. "ctrl+alt+space"
    on_press: Callable[[], None]
    # For push-to-talk: called when the main key is released.
    on_release: Callable[[], None] | None = None


class Inputs(Protocol):
    """Mouse and keyboard output. Every event it sends is marked as DeskPilot's own, so the
    InputMonitor can tell it from the user's."""

    def move_to(self, x: int, y: int) -> None: ...
    def button(self, button: str, up: bool) -> None: ...
    def click(self, x: int | None, y: int | None, button: str = "left", count: int = 1,
              modifiers: list[int] | None = None) -> None: ...
    def drag(self, start: tuple[int, int], end: tuple[int, int], modifiers: list[int] | None = None) -> None: ...
    def scroll(self, x: int | None, y: int | None, direction: str, amount: int,
               modifiers: list[int] | None = None) -> None: ...
    def key_combo(self, combo: str, repeat: int = 1) -> None: ...
    def press_combo(self, combo: str) -> list[int]: ...
    def release_keys(self, vks: list[int]) -> None: ...
    def type_text(self, text: str) -> None: ...
    def cursor_position(self) -> tuple[int, int]: ...


class Inspector(Protocol):
    """The accessibility tree of the foreground window. Used from one thread only."""

    def list_elements(self, max_items: int = 150, time_budget: float = 2.0) -> tuple[str, list[UIElement]]: ...
    def get(self, element_id: int) -> UIElement | None: ...
    def element_at(self, px: int, py: int) -> ElementInfo | None: ...
    def focused_element(self) -> ElementInfo | None: ...


class InputMonitor(Protocol):
    """Watches the user's own input while a task runs: Escape twice stops the run, any other
    keystroke, click, wheel or mouse movement pauses it. DeskPilot's own events are ignored."""

    def start(self) -> None: ...
    def stop(self) -> None: ...


class HotkeyService(Protocol):
    failed: list[str]  # labels of hotkeys another app already uses (set by start())

    def start(self) -> None: ...
    def stop(self) -> None: ...


class ScreenSource(Protocol):
    def primary_monitor(self) -> Monitor: ...
    def grab(self, left: int, top: int, width: int, height: int) -> Image:
        """An RGB image of that rectangle, in physical pixels."""
        ...


class Platform(ABC):
    name: str
    # Global shortcuts: key -> (combo, label). Keys: command, voice, pause.
    hotkeys_spec: dict[str, tuple[str, str]]

    @property
    def hotkey_labels(self) -> dict[str, str]:
        return {key: label for key, (_combo, label) in self.hotkeys_spec.items()}

    def prepare_process(self) -> None:
        """Called once at start-up, before any window or capture (e.g. DPI awareness)."""

    def worker_context(self) -> AbstractContextManager:
        """Per-thread set-up for the thread that runs a task (e.g. COM on Windows)."""
        from contextlib import nullcontext

        return nullcontext()

    @abstractmethod
    def inputs(self) -> Inputs: ...

    @abstractmethod
    def inspector(self) -> Inspector: ...

    @abstractmethod
    def input_monitor(self, control: RunControl) -> InputMonitor: ...

    @abstractmethod
    def hotkeys(self, hotkeys: list[Hotkey]) -> HotkeyService: ...

    @abstractmethod
    def screen_source(self) -> ScreenSource: ...

    @abstractmethod
    def exclude_from_capture(self, window_id: int) -> None:
        """Keep a DeskPilot window out of screenshots, so the model never sees or clicks it."""

    @abstractmethod
    def protect(self, data: bytes, description: str) -> bytes:
        """Encrypt data so only this user on this computer can read it back."""

    @abstractmethod
    def unprotect(self, data: bytes) -> bytes: ...

    def key_for_char(self, ch: str) -> tuple[int, bool] | None:
        """(virtual key, needs Shift) for a character on the current keyboard layout, or None
        to fall back to the US layout."""
        return None
