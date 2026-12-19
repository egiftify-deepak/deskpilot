"""Controls in the foreground window, as every platform's Inspector reports them, and the text
the model reads about them.

Reading the accessibility tree is far cheaper than a screenshot, so the agent can find "the Send
button" by name instead of by looking at pixels.
"""

from __future__ import annotations

from dataclasses import dataclass

from .screen import Geometry


@dataclass(frozen=True)
class UIElement:
    id: int
    name: str
    control_type: str
    left: int
    top: int
    right: int
    bottom: int

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2


def format_elements(title: str, elements: list[UIElement], geometry: Geometry, norm1000: bool = False) -> str:
    if not elements:
        return f"Window “{title}”: no named interactive controls found. Take a screenshot instead."
    space = "0-1000 relative coordinates" if norm1000 else "screenshot pixels"
    lines = [f"Window “{title}” — controls on the primary screen (centers in {space}):"]
    for e in elements:
        px, py = e.center
        if not (geometry.left <= px < geometry.left + geometry.phys_width
                and geometry.top <= py < geometry.top + geometry.phys_height):
            continue  # only the primary monitor is captured
        cx, cy = geometry.to_model(px, py)
        if norm1000:
            cx, cy = round(cx * 1000 / geometry.width), round(cy * 1000 / geometry.height)
        kind = e.control_type.replace("Control", "")
        label = e.name or "(no name)"
        lines.append(f"[{e.id}] {kind} '{label}' center=({cx}, {cy})")
    return "\n".join(lines)
