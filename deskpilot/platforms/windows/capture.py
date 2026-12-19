"""The ScreenSource for Windows: screenshots through mss (GDI), in physical pixels."""

from __future__ import annotations

from ..base import Monitor


class MssScreenSource:
    """mss objects are per-thread, so each call opens its own."""

    def primary_monitor(self) -> Monitor:
        import mss

        with mss.mss() as sct:
            mon = sct.monitors[1]  # [0] is the whole virtual desktop, [1] the primary monitor
        return Monitor(mon["left"], mon["top"], mon["width"], mon["height"])

    def grab(self, left: int, top: int, width: int, height: int):
        import mss
        from PIL import Image

        with mss.mss() as sct:
            raw = sct.grab({"left": left, "top": top, "width": width, "height": height})
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
