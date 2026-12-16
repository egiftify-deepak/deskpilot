"""Shared stop / pause state between the agent thread, the UI and the input hooks."""

from __future__ import annotations

import threading
import time
from typing import Callable


class StopRequested(Exception):
    """Raised inside the agent thread when the user stops the run."""


class RunControl:
    RESUME_GRACE_SECONDS = 1.5

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._stop = threading.Event()
        self._running = threading.Event()
        self._running.set()
        self._lock = threading.Lock()
        self._grace_until = 0.0
        self._suspend_depth = 0
        self.pause_reason: str | None = None
        self.on_change: Callable[[str, str | None], None] | None = None  # ("paused"|"resumed"|"stopped", reason)

    # ---- state -------------------------------------------------------------
    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    def stop(self) -> None:
        if not self._stop.is_set():
            self._stop.set()
            self._running.set()  # wake anything waiting on pause
            self._notify("stopped", None)

    def pause(self, reason: str) -> None:
        with self._lock:
            if self.stopped or self.paused:
                return
            self.pause_reason = reason
            self._running.clear()
        self._notify("paused", reason)

    def resume(self) -> None:
        with self._lock:
            if self.stopped or not self.paused:
                return
            self.pause_reason = None
            self._grace_until = self._clock() + self.RESUME_GRACE_SECONDS
            self._running.set()
        self._notify("resumed", None)

    def toggle_pause(self) -> None:
        if self.paused:
            self.resume()
        else:
            self.pause("Paused from the keyboard shortcut.")

    # ---- user input from the hooks ------------------------------------------
    def suspend_takeover(self):
        """Context manager: the user is expected to use mouse/keyboard (dialogs)."""
        control = self

        class _Suspend:
            def __enter__(self):
                with control._lock:
                    control._suspend_depth += 1

            def __exit__(self, *exc):
                with control._lock:
                    control._suspend_depth -= 1
                    control._grace_until = control._clock() + control.RESUME_GRACE_SECONDS

        return _Suspend()

    def user_took_over(self, what: str) -> None:
        with self._lock:
            ignore = self._suspend_depth > 0 or self._clock() < self._grace_until
        if not ignore:
            self.pause(f"You {what}, so DeskPilot paused and handed control back to you.")

    # ---- waiting -------------------------------------------------------------
    def checkpoint(self) -> None:
        """Block while paused; raise StopRequested if stopped."""
        while not self._running.wait(0.1):
            pass
        if self.stopped:
            raise StopRequested()

    def sleep(self, seconds: float) -> None:
        end = self._clock() + max(0.0, seconds)
        while True:
            self.checkpoint()
            remaining = end - self._clock()
            if remaining <= 0:
                return
            self._stop.wait(min(remaining, 0.1))

    def _notify(self, event: str, reason: str | None) -> None:
        callback = self.on_change
        if callback:
            callback(event, reason)
