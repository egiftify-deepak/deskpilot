"""Render the app icon to deskpilot/assets/deskpilot.ico (used by the .exe build)."""

import io
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deskpilot.ui.theme import _draw  # noqa: E402


def main() -> None:
    app = QApplication([])  # noqa: F841 - needed for QPixmap
    out = Path(__file__).resolve().parents[1] / "deskpilot" / "assets" / "deskpilot.ico"
    out.parent.mkdir(parents=True, exist_ok=True)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    _draw(256, paused=False).save(buffer, "PNG")
    image = Image.open(io.BytesIO(bytes(buffer.data())))
    image.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
