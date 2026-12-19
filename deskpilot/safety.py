"""Safety: a confirmation guard for consequential actions.

The model is told to call ask_user_confirmation before consequential actions. The
guard here is a second, independent check on the client: before a click or Enter
lands on a control whose name looks consequential ("Send", "Delete", "Buy now"...),
the user is asked first.

Watching for the user taking over is the platform's InputMonitor (platforms/).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Callable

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
        except Exception as exc:  # accessibility lookups can fail on any window
            log.debug("Accessibility lookup failed: %s", exc)
            return None


def _friendly(control_type: str) -> str:
    return control_type.replace("Control", "").lower() or "control"
