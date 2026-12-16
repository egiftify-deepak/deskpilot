"""Runs the computer toolset's member actions on this PC."""

from __future__ import annotations

import time
from dataclasses import dataclass

from . import keys
from .control import RunControl
from .screen import Screen

COMPUTER_ACTIONS = (
    "screenshot", "zoom", "left_click", "right_click", "middle_click", "double_click", "triple_click",
    "left_click_drag", "mouse_move", "left_mouse_down", "left_mouse_up", "cursor_position", "scroll",
    "type", "key", "hold_key", "wait",
)

SETTLE_SECONDS = 0.35  # let the UI repaint before a screenshot that follows input


@dataclass
class ToolOutput:
    text: str | None = None
    image_b64: str | None = None
    media_type: str = "image/png"
    is_error: bool = False

    def content(self) -> list[dict]:
        if self.image_b64:
            return [{"type": "image", "source": {"type": "base64", "media_type": self.media_type, "data": self.image_b64}}]
        return [{"type": "text", "text": self.text or "OK"}]


def _point(value, field: str = "coordinate") -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{field} must be [x, y]")
    x, y = value
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        raise ValueError(f"{field} must contain numbers")
    return float(x), float(y)


class ComputerExecutor:
    def __init__(self, screen: Screen, inputs, control: RunControl, clock=time.monotonic):
        self.screen = screen
        self.inputs = inputs
        self.control = control
        self._clock = clock
        self._last_input = 0.0
        self._held: list[int] = []

    def run(self, name: str, inp: dict) -> ToolOutput:
        handler = getattr(self, f"_do_{name}", None)
        if name not in COMPUTER_ACTIONS or handler is None:
            return ToolOutput(f"Unsupported action: {name}", is_error=True)
        self.control.checkpoint()
        try:
            return handler(inp or {})
        except (ValueError, KeyError, TypeError) as exc:
            return ToolOutput(f"Invalid input for {name}: {exc}", is_error=True)
        except OSError as exc:
            return ToolOutput(f"{name} failed: {exc.strerror or exc}", is_error=True)

    def release_all(self) -> None:
        """Let go of anything still held (after a stop or an error)."""
        if self._held:
            try:
                self.inputs.release_keys(self._held)
            finally:
                self._held = []

    # ---- helpers -----------------------------------------------------------
    def _phys(self, value, field: str = "coordinate") -> tuple[int, int]:
        x, y = _point(value, field)
        return self.screen.geometry.to_physical(x, y)

    def _optional_phys(self, inp: dict) -> tuple[int | None, int | None]:
        if inp.get("coordinate") is None:
            return None, None
        return self._phys(inp["coordinate"])

    def _touched(self) -> ToolOutput:
        self._last_input = self._clock()
        return ToolOutput("OK")

    def _settle(self) -> None:
        wait = SETTLE_SECONDS - (self._clock() - self._last_input)
        if wait > 0:
            self.control.sleep(wait)

    def _click(self, inp: dict, button: str, count: int) -> ToolOutput:
        x, y = self._optional_phys(inp)
        self.inputs.click(x, y, button=button, count=count, modifiers=keys.parse_modifiers(inp.get("text")))
        return self._touched()

    # ---- actions -----------------------------------------------------------
    def _do_screenshot(self, inp: dict) -> ToolOutput:
        self._settle()
        shot = self.screen.capture()
        return ToolOutput(image_b64=shot.data_b64, media_type=shot.media_type)

    def _do_zoom(self, inp: dict) -> ToolOutput:
        self._settle()
        shot = self.screen.zoom(inp.get("region"))
        return ToolOutput(image_b64=shot.data_b64, media_type=shot.media_type)

    def _do_left_click(self, inp: dict) -> ToolOutput:
        return self._click(inp, "left", 1)

    def _do_right_click(self, inp: dict) -> ToolOutput:
        return self._click(inp, "right", 1)

    def _do_middle_click(self, inp: dict) -> ToolOutput:
        return self._click(inp, "middle", 1)

    def _do_double_click(self, inp: dict) -> ToolOutput:
        return self._click(inp, "left", 2)

    def _do_triple_click(self, inp: dict) -> ToolOutput:
        return self._click(inp, "left", 3)

    def _do_left_click_drag(self, inp: dict) -> ToolOutput:
        start = self._phys(inp.get("start_coordinate"), "start_coordinate")
        end = self._phys(inp.get("coordinate"))
        self.inputs.drag(start, end, modifiers=keys.parse_modifiers(inp.get("text")))
        return self._touched()

    def _do_mouse_move(self, inp: dict) -> ToolOutput:
        self.inputs.move_to(*self._phys(inp.get("coordinate")))
        return self._touched()

    def _do_left_mouse_down(self, inp: dict) -> ToolOutput:
        self.inputs.button("left", up=False)
        return self._touched()

    def _do_left_mouse_up(self, inp: dict) -> ToolOutput:
        self.inputs.button("left", up=True)
        return self._touched()

    def _do_cursor_position(self, inp: dict) -> ToolOutput:
        from . import winapi

        x, y = self.screen.geometry.to_model(*winapi.get_cursor_pos())
        return ToolOutput(f"X={x}, Y={y}")

    def _do_scroll(self, inp: dict) -> ToolOutput:
        x, y = self._optional_phys(inp)
        amount = int(inp.get("scroll_amount", 3))
        if not 1 <= amount <= 100:
            raise ValueError("scroll_amount must be between 1 and 100")
        self.inputs.scroll(x, y, str(inp.get("scroll_direction", "")), amount,
                           modifiers=keys.parse_modifiers(inp.get("text")))
        return self._touched()

    def _do_type(self, inp: dict) -> ToolOutput:
        text = inp.get("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string")
        # Type in chunks so Stop / Pause takes effect during long text.
        for start in range(0, len(text), 64):
            self.control.checkpoint()
            self.inputs.type_text(text[start:start + 64])
        return self._touched()

    def _do_key(self, inp: dict) -> ToolOutput:
        repeat = int(inp.get("repeat", 1))
        if not 1 <= repeat <= 100:
            raise ValueError("repeat must be between 1 and 100")
        combo = str(inp.get("text", ""))
        for _ in range(repeat):
            self.control.checkpoint()
            self.inputs.key_combo(combo)
        return self._touched()

    def _do_hold_key(self, inp: dict) -> ToolOutput:
        duration = float(inp.get("duration", 1))
        if not 0 <= duration <= 300:
            raise ValueError("duration must be between 0 and 300 seconds")
        self._held = self.inputs.press_combo(str(inp.get("text", "")))
        try:
            self.control.sleep(duration)
        finally:
            self.release_all()
        return self._touched()

    def _do_wait(self, inp: dict) -> ToolOutput:
        duration = float(inp.get("duration", 1))
        if not 0 <= duration <= 300:
            raise ValueError("duration must be between 0 and 300 seconds")
        self.control.sleep(duration)
        return ToolOutput("OK")
