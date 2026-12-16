"""Screenshots of the primary monitor, sized to fit Claude's image limits.

The computer toolset does not resize screenshots for us: an image over the limits
is rejected. So we downscale to a chosen long edge and map Claude's coordinates
(which are in the pixel space of the screenshots we send) back to physical pixels.
"""

from __future__ import annotations

import base64
import io
import math
import threading
from dataclasses import dataclass

# Limits for Claude Opus 4.7 and later, which covers every model with the toolset.
MAX_LONG_EDGE = 2576
MAX_VISUAL_TOKENS = 4784
PATCH = 28


def fits_limits(width: int, height: int, max_edge: int = MAX_LONG_EDGE, max_tokens: int = MAX_VISUAL_TOKENS) -> bool:
    return (
        math.ceil(width / PATCH) * PATCH <= max_edge
        and math.ceil(height / PATCH) * PATCH <= max_edge
        and math.ceil(width / PATCH) * math.ceil(height / PATCH) <= max_tokens
    )


def target_size(width: int, height: int, long_edge: int) -> tuple[int, int]:
    """Largest aspect-preserving size with the long edge <= long_edge that fits the limits."""
    scale = min(1.0, long_edge / max(width, height))
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    while not fits_limits(w, h):
        scale *= 0.97
        w, h = max(1, round(width * scale)), max(1, round(height * scale))
    return w, h


@dataclass(frozen=True)
class Geometry:
    """Maps between screenshot space (what Claude sees) and physical screen pixels."""

    left: int
    top: int
    phys_width: int
    phys_height: int
    width: int
    height: int

    def to_physical(self, x: float, y: float) -> tuple[int, int]:
        x = min(max(float(x), 0.0), self.width - 1)
        y = min(max(float(y), 0.0), self.height - 1)
        px = self.left + round(x * self.phys_width / self.width)
        py = self.top + round(y * self.phys_height / self.height)
        return min(px, self.left + self.phys_width - 1), min(py, self.top + self.phys_height - 1)

    def to_model(self, px: int, py: int) -> tuple[int, int]:
        x = round((px - self.left) * self.width / self.phys_width)
        y = round((py - self.top) * self.height / self.phys_height)
        return min(max(x, 0), self.width - 1), min(max(y, 0), self.height - 1)


@dataclass(frozen=True)
class Shot:
    data_b64: str
    media_type: str
    width: int
    height: int


class Screen:
    """Primary-monitor capture. mss objects are per-thread, so each call opens its own."""

    def __init__(self, long_edge: int = 1280):
        self.long_edge = long_edge
        self._lock = threading.Lock()
        self._geometry: Geometry | None = None

    def _monitor(self, sct) -> dict:
        return sct.monitors[1]  # [0] is the whole virtual desktop, [1] the primary monitor

    def refresh_geometry(self) -> Geometry:
        import mss

        with mss.mss() as sct:
            mon = self._monitor(sct)
        return self._set_geometry(mon)

    def _set_geometry(self, mon: dict) -> Geometry:
        w, h = target_size(mon["width"], mon["height"], self.long_edge)
        geometry = Geometry(mon["left"], mon["top"], mon["width"], mon["height"], w, h)
        with self._lock:
            self._geometry = geometry
        return geometry

    @property
    def geometry(self) -> Geometry:
        with self._lock:
            geometry = self._geometry
        return geometry or self.refresh_geometry()

    def capture(self) -> Shot:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            mon = self._monitor(sct)
            raw = sct.grab(mon)
        geometry = self._set_geometry(mon)
        image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        if image.size != (geometry.width, geometry.height):
            image = image.resize((geometry.width, geometry.height), Image.Resampling.LANCZOS)
        return Shot(_encode_png(image), "image/png", geometry.width, geometry.height)

    def zoom(self, region: list[float]) -> Shot:
        """Capture [x0, y0, x1, y1] (screenshot space) at full physical resolution."""
        import mss
        from PIL import Image

        if not isinstance(region, (list, tuple)) or len(region) != 4:
            raise ValueError("region must be [x0, y0, x1, y1]")
        geometry = self.geometry
        x0, y0 = geometry.to_physical(region[0], region[1])
        x1, y1 = geometry.to_physical(region[2], region[3])
        left, right = sorted((x0, x1))
        top, bottom = sorted((y0, y1))
        if right - left < 2 or bottom - top < 2:
            raise ValueError("zoom region is too small")
        with mss.mss() as sct:
            raw = sct.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
        image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        w, h = target_size(image.width, image.height, MAX_LONG_EDGE)
        if (w, h) != image.size:
            image = image.resize((w, h), Image.Resampling.LANCZOS)
        return Shot(_encode_png(image), "image/png", w, h)


def _encode_png(image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", compress_level=4)
    return base64.b64encode(buffer.getvalue()).decode("ascii")
