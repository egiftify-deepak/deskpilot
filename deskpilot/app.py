"""DeskPilot tray app entry point."""

from __future__ import annotations

import logging
import sys

from . import winapi
from .config import config_dir


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not winapi.IS_WINDOWS:
        print("DeskPilot runs on Windows only.", file=sys.stderr)
        return 1
    winapi.enable_dpi_awareness()

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .controller import Controller
    from .ui import theme

    app = QApplication(sys.argv)
    app.setApplicationName("DeskPilot")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(theme.app_icon())

    lock = QLockFile(str(config_dir() / "deskpilot.lock"))
    if not lock.tryLock(100):
        QMessageBox.information(None, "DeskPilot", "DeskPilot is already running. Look for its icon in the system tray.")
        return 0

    controller = Controller(app)
    controller.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
