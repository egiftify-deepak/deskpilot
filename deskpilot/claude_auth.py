"""Claude browser sign-in through Anthropic's `ant` command line tool.

`ant auth login` opens the browser, the user signs in to the Claude Console, and the
sign-in is saved under %APPDATA%\\Anthropic. The Anthropic SDK then finds it on its own,
so DeskPilot needs no API key. DeskPilot never reads that credentials file; it only
checks that it exists.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

RELEASES_URL = "https://github.com/anthropics/anthropic-cli/releases"
CREATE_NEW_CONSOLE = 0x00000010


def _config_dir() -> Path:
    custom = os.environ.get("ANTHROPIC_CONFIG_DIR")
    if custom:
        return Path(custom)
    return Path(os.environ.get("APPDATA") or Path.home()) / "Anthropic"


def is_signed_in(profile: str = "default") -> bool:
    return (_config_dir() / "credentials" / f"{profile}.json").is_file()


def find_ant() -> str | None:
    """Anthropic's `ant`, skipping Apache Ant (the Java build tool of the same name)."""
    candidates = []
    on_path = shutil.which("ant")
    if on_path:
        candidates.append(on_path)
    gobin = os.environ.get("GOBIN") or str(Path.home() / "go" / "bin")
    candidates.append(str(Path(gobin) / "ant.exe"))
    candidates.append(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ant" / "ant.exe"))
    for path in candidates:
        if not Path(path).is_file():
            continue
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10,
                                 creationflags=0x08000000)  # CREATE_NO_WINDOW
        except (OSError, subprocess.TimeoutExpired):
            continue
        text = (out.stdout + out.stderr).lower()
        if "apache" not in text and "buildfile" not in text:
            return path
    return None


def start_sign_in(ant_path: str) -> subprocess.Popen:
    """Run `ant auth login` in its own console window (it may ask the user to paste a code)."""
    return subprocess.Popen([ant_path, "auth", "login"], creationflags=CREATE_NEW_CONSOLE)


def sign_out(ant_path: str) -> None:
    subprocess.run([ant_path, "auth", "logout"], capture_output=True, timeout=30, creationflags=0x08000000)
