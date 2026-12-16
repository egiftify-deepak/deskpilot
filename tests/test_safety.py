from deskpilot.safety import ActionGuard, ElementInfo, is_risky_label


def make_guard(at=None, focused=None):
    return ActionGuard(
        element_at=lambda x, y: at,
        focused_element=lambda: focused,
        to_physical=lambda x, y: (int(x), int(y)),
    )


def test_risky_labels():
    for label in ["Send", "Delete", "Buy now", "Place order", "Submit", "Empty Recycle Bin", "Pay $20.00"]:
        assert is_risky_label(label), label
    for label in ["Settings", "Search", "Sender name", "Compose", "", None, "Deleted Items"]:
        assert not is_risky_label(label), label


def test_click_on_risky_button_needs_confirmation():
    guard = make_guard(at=ElementInfo("Send", "ButtonControl"))
    summary = guard.check("left_click", {"coordinate": [10, 20]})
    assert summary and "Send" in summary


def test_click_on_harmless_button_passes():
    guard = make_guard(at=ElementInfo("Compose", "ButtonControl"))
    assert guard.check("left_click", {"coordinate": [10, 20]}) is None


def test_click_without_coordinate_passes():
    guard = make_guard(at=ElementInfo("Send", "ButtonControl"))
    assert guard.check("left_click", {}) is None


def test_enter_on_focused_risky_button():
    guard = make_guard(focused=ElementInfo("Delete", "ButtonControl"))
    assert guard.check("key", {"text": "Return"})
    # Enter in a text box named "Delete reason" is typing, not a button press.
    guard = make_guard(focused=ElementInfo("Delete reason", "EditControl"))
    assert guard.check("key", {"text": "Return"}) is None


def test_always_risky_combos():
    guard = make_guard()
    assert guard.check("key", {"text": "shift+Delete"})
    assert guard.check("key", {"text": "ctrl+Return"})
    assert guard.check("key", {"text": "ctrl+c"}) is None


def test_lookup_failures_do_not_block():
    def boom(*_):
        raise RuntimeError("UIA failed")

    guard = ActionGuard(boom, boom, lambda x, y: (x, y))
    assert guard.check("left_click", {"coordinate": [1, 2]}) is None
