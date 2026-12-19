"""Inputs for Windows: mouse and keyboard output through SendInput, in physical pixels."""

from __future__ import annotations

import time

from ... import keys
from . import winapi
from .winapi import (
    KEYEVENTF_EXTENDEDKEY,
    KEYEVENTF_KEYUP,
    KEYEVENTF_UNICODE,
    MOUSEEVENTF_ABSOLUTE,
    MOUSEEVENTF_HWHEEL,
    MOUSEEVENTF_LEFTDOWN,
    MOUSEEVENTF_LEFTUP,
    MOUSEEVENTF_MIDDLEDOWN,
    MOUSEEVENTF_MIDDLEUP,
    MOUSEEVENTF_MOVE,
    MOUSEEVENTF_RIGHTDOWN,
    MOUSEEVENTF_RIGHTUP,
    MOUSEEVENTF_VIRTUALDESK,
    MOUSEEVENTF_WHEEL,
    WHEEL_DELTA,
    key_input,
    mouse_input,
    send_inputs,
)

_BUTTONS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def _key_event(vk: int, up: bool) -> winapi.INPUT:
    flags = KEYEVENTF_KEYUP if up else 0
    if vk in keys.EXTENDED:
        flags |= KEYEVENTF_EXTENDEDKEY
    return key_input(vk=vk, flags=flags)


class InputController:
    """Sends tagged input events. Every method is synchronous."""

    def __init__(self, sleep=time.sleep):
        self._sleep = sleep

    # ---- mouse -------------------------------------------------------------
    def move_to(self, x: int, y: int) -> None:
        left, top, width, height = winapi.virtual_screen()
        nx = round((x - left) * 65535 / max(width - 1, 1))
        ny = round((y - top) * 65535 / max(height - 1, 1))
        send_inputs([mouse_input(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, nx, ny)])

    def button(self, button: str, up: bool) -> None:
        down_flag, up_flag = _BUTTONS[button]
        send_inputs([mouse_input(up_flag if up else down_flag)])

    def click(self, x: int | None, y: int | None, button: str = "left", count: int = 1,
              modifiers: list[int] | None = None) -> None:
        modifiers = modifiers or []
        if x is not None and y is not None:
            self.move_to(x, y)
            self._sleep(0.02)
        self._press(modifiers)
        try:
            down_flag, up_flag = _BUTTONS[button]
            for i in range(count):
                send_inputs([mouse_input(down_flag), mouse_input(up_flag)])
                if i + 1 < count:
                    self._sleep(0.04)
        finally:
            self._release(modifiers)

    def drag(self, start: tuple[int, int], end: tuple[int, int], modifiers: list[int] | None = None) -> None:
        modifiers = modifiers or []
        self.move_to(*start)
        self._sleep(0.03)
        self._press(modifiers)
        try:
            self.button("left", up=False)
            steps = 12
            for i in range(1, steps + 1):
                x = round(start[0] + (end[0] - start[0]) * i / steps)
                y = round(start[1] + (end[1] - start[1]) * i / steps)
                self.move_to(x, y)
                self._sleep(0.012)
            self.button("left", up=True)
        finally:
            self._release(modifiers)

    def scroll(self, x: int | None, y: int | None, direction: str, amount: int,
               modifiers: list[int] | None = None) -> None:
        modifiers = modifiers or []
        if x is not None and y is not None:
            self.move_to(x, y)
            self._sleep(0.02)
        if direction in ("up", "down"):
            flag = MOUSEEVENTF_WHEEL
            delta = WHEEL_DELTA if direction == "up" else -WHEEL_DELTA
        elif direction in ("left", "right"):
            flag = MOUSEEVENTF_HWHEEL
            delta = WHEEL_DELTA if direction == "right" else -WHEEL_DELTA
        else:
            raise ValueError(f"scroll_direction must be up, down, left or right, got {direction!r}")
        self._press(modifiers)
        try:
            for _ in range(max(1, amount)):
                send_inputs([mouse_input(flag, data=delta)])
                self._sleep(0.015)
        finally:
            self._release(modifiers)

    # ---- keyboard ----------------------------------------------------------
    def key_combo(self, combo: str, repeat: int = 1) -> None:
        vks = keys.parse_combo(combo)
        for i in range(max(1, repeat)):
            self._press(vks)
            self._release(vks)
            if i + 1 < repeat:
                self._sleep(0.02)

    def press_combo(self, combo: str) -> list[int]:
        vks = keys.parse_combo(combo)
        self._press(vks)
        return vks

    def release_keys(self, vks: list[int]) -> None:
        self._release(vks)

    def cursor_position(self) -> tuple[int, int]:
        return winapi.get_cursor_pos()

    def type_text(self, text: str) -> None:
        for index, ch in enumerate(text):
            if ch == "\r":
                continue
            if ch == "\n":
                send_inputs([_key_event(keys.VK_RETURN, False), _key_event(keys.VK_RETURN, True)])
            elif ch == "\t":
                send_inputs([_key_event(keys.VK_TAB, False), _key_event(keys.VK_TAB, True)])
            else:
                units = ch.encode("utf-16-le")
                events = []
                for i in range(0, len(units), 2):
                    code = int.from_bytes(units[i:i + 2], "little")
                    events.append(key_input(scan=code, flags=KEYEVENTF_UNICODE))
                    events.append(key_input(scan=code, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
                send_inputs(events)
            # Some apps drop characters when they arrive too fast.
            if index % 16 == 15:
                self._sleep(0.01)

    def _press(self, vks: list[int]) -> None:
        if vks:
            send_inputs([_key_event(vk, False) for vk in vks])

    def _release(self, vks: list[int]) -> None:
        if vks:
            send_inputs([_key_event(vk, True) for vk in reversed(vks)])
