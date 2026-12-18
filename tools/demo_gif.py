"""Render docs/demo.gif: an animated walkthrough of one task, drawn from DeskPilot's own windows.

This is not a screen recording. Like tools/screenshots.py, every frame comes from QWidget.grab()
on windows that are laid out but never shown on screen, and no task runs. The status and action
lines use the same wording the app shows.

    python tools/demo_gif.py
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from screenshots import HOTKEYS, ROOT, TASK, command_bar, grab, offscreen  # noqa: E402

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from deskpilot.ui import theme  # noqa: E402
from deskpilot.ui.dialogs import ConfirmDialog  # noqa: E402
from deskpilot.ui.overlay import Overlay  # noqa: E402

OUT = ROOT / "docs" / "demo.gif"
WIDTH, HEIGHT = 1200, 560   # logical size of the scene
GIF_WIDTH = 960             # width of the saved GIF
BACKDROP = QColor("#24304a")

# (note, action) pairs, in the app's own wording (agent.describe_action and the UI-element tools).
STEPS = [
    (TASK, "Looking at the screen"),
    ("Looking for last week's sales export in File Explorer.", "Reading the window's controls"),
    ("Found sales-export.xlsx in Downloads. Opening Outlook to email it.", "Clicking button “New Email”"),
    ("Attaching sales-export.xlsx and addressing the email to Priya.", "Typing “Priya”"),
]
CONFIRM = "Click “Send” in Outlook to email sales-export.xlsx to Priya."
DONE = "Emailed sales-export.xlsx to Priya."


class Scene:
    """Draws frames: the backdrop, a caption and whichever windows are on screen."""

    def __init__(self, ratio: float):
        self.ratio = ratio

    def frame(self, caption: str, bar: QPixmap | None = None, bubble: QPixmap | None = None,
              dialog: QPixmap | None = None) -> Image.Image:
        image = QPixmap(round(WIDTH * self.ratio), round(HEIGHT * self.ratio))
        image.setDevicePixelRatio(self.ratio)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(QRect(0, 0, WIDTH, HEIGHT), BACKDROP)
        if bar is not None:
            size = bar.deviceIndependentSize()
            p.drawPixmap(QPoint(round(WIDTH - size.width()) // 2, 70), bar)
        if bubble is not None:
            size = bubble.deviceIndependentSize()
            p.drawPixmap(QPoint(round(WIDTH - size.width() - 32), round(HEIGHT - size.height() - 32)), bubble)
        if dialog is not None:
            size = dialog.deviceIndependentSize()
            p.setPen(QColor(theme.BORDER))
            box = QRect(round(WIDTH - size.width()) // 2 - 1, 140 - 1, round(size.width()) + 1, round(size.height()) + 1)
            p.drawRect(box)
            p.drawPixmap(QPoint(round(WIDTH - size.width()) // 2, 140), dialog)
        p.setPen(QColor(255, 255, 255, 220))
        font = QFont(p.font())
        font.setPointSize(13)
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        p.drawText(QRect(32, HEIGHT - 64, 700, 40), Qt.AlignLeft | Qt.AlignVCenter, caption)
        p.end()
        return to_pil(image)


def to_pil(pixmap: QPixmap) -> Image.Image:
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    pixmap.save(buffer, "PNG")
    image = Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGB")
    height = round(image.height * GIF_WIDTH / image.width)
    return image.resize((GIF_WIDTH, height), Image.LANCZOS)


def build_frames() -> list[tuple[Image.Image, int]]:
    """Return (frame, milliseconds) pairs."""
    frames: list[tuple[Image.Image, int]] = []
    bar = command_bar()
    bubble = offscreen(Overlay(HOTKEYS["pause"]))
    scene = Scene(grab(bar).devicePixelRatio())

    typing = "1. Press Ctrl+Alt+Space and type (or say) a task"
    bar.input.setText("")
    frames.append((scene.frame(typing, bar=grab(bar)), 900))
    for n in range(2, len(TASK) + 2, 2):
        bar.input.setText(TASK[:n])
        frames.append((scene.frame(typing, bar=grab(bar)), 45))
    frames.append((scene.frame(typing, bar=grab(bar)), 1000))

    working = "2. DeskPilot works on your desktop and says what it's doing"
    bubble.start(TASK)
    for note, action in STEPS:
        bubble.set_note(note)
        bubble.set_action(action)
        frames.append((scene.frame(working, bubble=grab(bubble)), 1700))

    asking = "3. It asks before sending, deleting or buying"
    dialog = offscreen(ConfirmDialog(CONFIRM))
    frames.append((scene.frame(asking, bubble=grab(bubble), dialog=grab(dialog)), 2600))

    done = "4. Done. Move the mouse at any time to take over"
    bubble.finish("Done", DONE)
    frames.append((scene.frame(done, bubble=grab(bubble)), 3000))
    return frames


def save_gif(frames: list[tuple[Image.Image, int]]) -> None:
    # One shared palette, taken from the frames with the most colours, so nothing flickers.
    sample = [frames[-1][0], frames[-2][0], frames[-3][0]]
    mosaic = Image.new("RGB", (sample[0].width, sample[0].height * len(sample)))
    for i, image in enumerate(sample):
        mosaic.paste(image, (0, image.height * i))
    palette = mosaic.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    images = [image.quantize(palette=palette, dither=Image.Dither.NONE) for image, _ in frames]
    images[0].save(OUT, save_all=True, append_images=images[1:], duration=[ms for _, ms in frames],
                   loop=0, optimize=True, disposal=1)


def main() -> None:
    app = QApplication(sys.argv)
    app.setWindowIcon(theme.app_icon())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    frames = build_frames()
    save_gif(frames)
    seconds = sum(ms for _, ms in frames) / 1000
    print(f"{OUT.relative_to(ROOT)}  {len(frames)} frames, {seconds:.1f}s, {OUT.stat().st_size / 1024:.0f} KB")
    app.quit()


if __name__ == "__main__":
    main()
