"""The Inspector for Windows: named controls in the foreground window, through UI Automation."""

from __future__ import annotations

import logging
import time

from ...elements import UIElement
from ...safety import ElementInfo

log = logging.getLogger(__name__)

INTERACTIVE = {
    "ButtonControl", "SplitButtonControl", "EditControl", "ComboBoxControl", "CheckBoxControl",
    "RadioButtonControl", "MenuItemControl", "HyperlinkControl", "ListItemControl", "TabItemControl",
    "TreeItemControl", "DataItemControl", "SliderControl", "SpinnerControl", "DocumentControl",
}


class UIAInspector:
    """Must be used from one thread (UI Automation is initialised per thread)."""

    def __init__(self):
        self._elements: dict[int, UIElement] = {}
        self._auto = None

    def _module(self):
        if self._auto is None:
            import uiautomation  # imported lazily: it initialises COM on import

            uiautomation.SetGlobalSearchTimeout(1)
            self._auto = uiautomation
        return self._auto

    def list_elements(self, max_items: int = 150, time_budget: float = 2.0) -> tuple[str, list[UIElement]]:
        auto = self._module()
        root = auto.GetForegroundControl()
        if root is None:
            return "", []
        title = root.Name or "(untitled window)"
        deadline = time.monotonic() + time_budget
        found: list[UIElement] = []
        for control, _depth in auto.WalkControl(root, includeTop=False, maxDepth=14):
            if time.monotonic() > deadline or len(found) >= max_items:
                break
            try:
                ctype = control.ControlTypeName
                if ctype not in INTERACTIVE:
                    continue
                name = (control.Name or "").strip()
                if not name and ctype not in ("EditControl", "DocumentControl", "ComboBoxControl"):
                    continue
                rect = control.BoundingRectangle
                if rect.width() <= 0 or rect.height() <= 0 or control.IsOffscreen:
                    continue
                found.append(UIElement(len(found) + 1, name[:80], ctype, rect.left, rect.top, rect.right, rect.bottom))
            except Exception:  # elements vanish while we walk
                continue
        self._elements = {e.id: e for e in found}
        return title, found

    def get(self, element_id: int) -> UIElement | None:
        return self._elements.get(element_id)

    def element_at(self, px: int, py: int) -> ElementInfo | None:
        auto = self._module()
        control = auto.ControlFromPoint(px, py)
        if control is None:
            return None
        return ElementInfo(control.Name or "", control.ControlTypeName or "")

    def focused_element(self) -> ElementInfo | None:
        auto = self._module()
        control = auto.GetFocusedControl()
        if control is None:
            return None
        return ElementInfo(control.Name or "", control.ControlTypeName or "")
