"""DeskPilot tray app entry point."""

from __future__ import annotations

import logging
import sys

from .config import config_dir
from .platforms import UnsupportedPlatform, current


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        platform = current()
    except UnsupportedPlatform as exc:
        print(exc, file=sys.stderr)
        return 1
    platform.prepare_process()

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
