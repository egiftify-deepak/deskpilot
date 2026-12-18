"""Render README screenshots of DeskPilot's windows into docs/screenshots/.

Each window is drawn straight to an image with QWidget.grab(): nothing is shown on screen, the
desktop is never captured, and no task runs. Settings are the defaults and sign-in status text is
fixed, so nothing about the machine that runs this ends up in the images.

    python tools/screenshots.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from deskpilot.config import Settings  # noqa: E402
from deskpilot.ui import theme  # noqa: E402
from deskpilot.ui.command_bar import CommandBar  # noqa: E402
from deskpilot.ui.dialogs import ConfirmDialog, SettingsDialog  # noqa: E402
from deskpilot.ui.overlay import Overlay  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
HOTKEYS = {"command": "Ctrl+Alt+Space", "voice": "Ctrl+Alt+V (hold)", "pause": "Ctrl+Alt+P"}
TASK = "Open last week's sales export and email it to Priya"


def offscreen(widget):
    """Mark a window so showing it lays it out but never puts it on the screen. Set this before
    anything can call show() on it (Overlay.start() does)."""
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    return widget


def grab(widget) -> QPixmap:
    """Lay the window out for real (shown, but never on screen), then draw it to an image."""
    assert widget.testAttribute(Qt.WA_DontShowOnScreen)
    widget.show()
    for _ in range(3):
        QApplication.processEvents()
        widget.adjustSize()
    pixmap = widget.grab()
    widget.hide()
    return pixmap


def command_bar() -> CommandBar:
    bar = offscreen(CommandBar(HOTKEYS["command"], HOTKEYS["voice"]))
    bar.input.setText(TASK)
    return bar


def overlay() -> Overlay:
    view = offscreen(Overlay(HOTKEYS["pause"]))
    view.start(TASK)
    view.set_note("Found the export in Downloads. Opening Outlook to start a new message.")
    view.set_action("Clicking button “New Email”")
    return view


def settings_dialog(provider: str) -> SettingsDialog:
    settings = Settings()
    settings.provider = provider
    dialog = offscreen(SettingsDialog(settings, HOTKEYS))
    dialog.claude_status.setText("Not signed in with the browser.")
    dialog.chatgpt_status.setText("Not signed in.")
    return dialog


def main() -> None:
    app = QApplication(sys.argv)
    app.setWindowIcon(theme.app_icon())
    OUT.mkdir(parents=True, exist_ok=True)

    bar = grab(command_bar())
    bubble = grab(overlay())
    shots = {
        "command-bar.png": bar,
        "status-bubble.png": bubble,
        "confirm.png": grab(offscreen(ConfirmDialog("Click “Send” in Outlook to email sales-export.xlsx to Priya."))),
        "settings-local.png": grab(settings_dialog("local")),
        "settings-claude.png": grab(settings_dialog("claude")),
        "settings-chatgpt.png": grab(settings_dialog("openai")),
    }
    for name, pixmap in shots.items():
        path = OUT / name
        if not pixmap.save(str(path)):
            raise SystemExit(f"Couldn't write {path}")
        print(f"{path.relative_to(ROOT)}  {pixmap.width()}x{pixmap.height()}")
    app.quit()


if __name__ == "__main__":
    main()
