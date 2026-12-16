import threading
import time

import pytest

from deskpilot.control import RunControl, StopRequested


def test_pause_resume_and_events():
    events = []
    control = RunControl()
    control.on_change = lambda e, r: events.append(e)
    control.pause("x")
    assert control.paused and control.pause_reason == "x"
    control.resume()
    assert not control.paused
    assert events == ["paused", "resumed"]


def test_stop_wakes_a_paused_checkpoint():
    control = RunControl()
    control.pause("waiting")
    raised = []

    def worker():
        try:
            control.checkpoint()
        except StopRequested:
            raised.append(True)

    t = threading.Thread(target=worker)
    t.start()
    time.sleep(0.15)
    control.stop()
    t.join(2)
    assert raised == [True]


def test_takeover_ignored_while_suspended_and_during_grace():
    now = [100.0]
    control = RunControl(clock=lambda: now[0])
    with control.suspend_takeover():
        control.user_took_over("moved the mouse")
    assert not control.paused  # inside a dialog
    control.user_took_over("moved the mouse")
    assert not control.paused  # grace right after the dialog closes
    now[0] += 5
    control.user_took_over("moved the mouse")
    assert control.paused and "moved the mouse" in control.pause_reason


def test_sleep_raises_on_stop():
    control = RunControl()
    threading.Timer(0.1, control.stop).start()
    with pytest.raises(StopRequested):
        control.sleep(5)
