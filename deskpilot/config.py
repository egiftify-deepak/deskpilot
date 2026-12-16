"""Settings, run modes and API key storage."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

log = logging.getLogger(__name__)

APP_NAME = "DeskPilot"
KEYRING_SERVICE = "DeskPilot"
KEYRING_USERS = {"claude": "anthropic_api_key", "openai": "openai_api_key"}
KEY_ENV_VARS = {"claude": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), "openai": ("OPENAI_API_KEY",)}

PROVIDERS = {"claude": "Claude (Anthropic)", "openai": "ChatGPT (OpenAI)"}
DEFAULT_OPENAI_MODEL = "gpt-6.2-sol"


@dataclass(frozen=True)
class ModeSpec:
    """How a run mode talks to the API."""

    label: str
    model: str
    effort: str
    # Progress notes between tool calls arrive as thinking blocks; "updates"
    # display turns them into short readable summaries (Opus 5.5 / Sonnet 5.5 / Fable).
    display_updates: bool
    # Server-side refusal fallbacks (not offered for Haiku 5.5).
    fallbacks: bool
    # Opus 5.5 supports fast mode (speed="fast") at a premium price.
    turbo_capable: bool


MODES: dict[str, ModeSpec] = {
    "fast": ModeSpec(
        label="Fast (Claude Haiku 5.5)",
        model="claude-haiku-5-5",
        effort="low",
        display_updates=False,
        fallbacks=False,
        turbo_capable=False,
    ),
    "balanced": ModeSpec(
        label="Balanced (Claude Opus 5.5, low effort)",
        model="claude-opus-5-5",
        effort="low",
        display_updates=True,
        fallbacks=True,
        turbo_capable=True,
    ),
    "thorough": ModeSpec(
        label="Thorough (Claude Opus 5.5, high effort)",
        model="claude-opus-5-5",
        effort="high",
        display_updates=True,
        fallbacks=True,
        turbo_capable=True,
    ),
}

SCREENSHOT_SIZES = (1024, 1280, 1600, 1920)
WHISPER_MODELS = ("tiny.en", "base.en", "small.en")


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Settings:
    provider: str = "claude"
    openai_model: str = DEFAULT_OPENAI_MODEL
    mode: str = "balanced"
    turbo: bool = False
    max_steps: int = 60
    screenshot_long_edge: int = 1280
    confirm_risky: bool = True
    voice_enabled: bool = False
    voice_auto_submit: bool = True
    speak_replies: bool = False
    whisper_model: str = "base.en"

    @property
    def mode_spec(self) -> ModeSpec:
        return MODES[self.mode]

    def normalized(self) -> "Settings":
        if self.provider not in PROVIDERS:
            self.provider = "claude"
        if not isinstance(self.openai_model, str) or not self.openai_model.strip():
            self.openai_model = DEFAULT_OPENAI_MODEL
        self.openai_model = self.openai_model.strip()
        if self.mode not in MODES:
            self.mode = "balanced"
        if self.screenshot_long_edge not in SCREENSHOT_SIZES:
            self.screenshot_long_edge = 1280
        if self.whisper_model not in WHISPER_MODELS:
            self.whisper_model = "base.en"
        self.max_steps = max(5, min(int(self.max_steps), 300))
        return self

    @classmethod
    def path(cls) -> Path:
        return config_dir() / "settings.json"

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or cls.path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as exc:
            log.warning("Ignoring unreadable settings file %s: %s", path, exc)
            return cls()
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in raw.items() if k in known}
        try:
            return cls(**values).normalized()
        except (TypeError, ValueError):
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or self.path()
        path.write_text(json.dumps(asdict(self.normalized()), indent=2), encoding="utf-8")


def get_api_key(provider: str = "claude") -> str | None:
    """The provider's API key saved in Windows Credential Manager, if any."""
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, KEYRING_USERS[provider]) or None
    except Exception as exc:  # keyring backends raise many types
        log.warning("Could not read the %s API key from the credential store: %s", provider, exc)
        return None


def set_api_key(provider: str, key: str | None) -> None:
    import keyring

    user = KEYRING_USERS[provider]
    if key:
        keyring.set_password(KEYRING_SERVICE, user, key)
    else:
        try:
            keyring.delete_password(KEYRING_SERVICE, user)
        except keyring.errors.PasswordDeleteError:
            pass


def has_credentials(provider: str = "claude") -> bool:
    """True when a key is stored, or the provider's SDK can find one in the environment."""
    return bool(get_api_key(provider) or any(os.environ.get(name) for name in KEY_ENV_VARS[provider]))
