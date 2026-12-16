"""Entry script for the PyInstaller build (the package uses relative imports)."""

import sys

from deskpilot.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
