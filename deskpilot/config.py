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

PROVIDERS = {
    "local": "Local model (free, Ollama)",
    "claude": "Claude (Anthropic)",
    "openai": "ChatGPT (OpenAI)",
}
PROVIDER_SHORT_NAMES = {"local": "Local model", "claude": "Claude", "openai": "ChatGPT"}
DEFAULT_OPENAI_MODEL = "gpt-6.2-sol"
OPENAI_AUTH_MODES = {"chatgpt": "Sign in with ChatGPT (uses your ChatGPT plan)", "key": "OpenAI API key"}
DEFAULT_LOCAL_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_MODEL = "qwen3-vl:8b"
# How the model writes screen positions: Qwen3-VL uses 0-1000 relative coordinates.
COORDINATE_MODES = {"norm1000": "0–1000 relative (Qwen3-VL)", "pixels": "Screenshot pixels"}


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


def _text(value, default: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else default


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Settings:
    provider: str = "local"
    openai_model: str = DEFAULT_OPENAI_MODEL
    openai_auth: str = "chatgpt"
    local_url: str = DEFAULT_LOCAL_URL
    local_model: str = DEFAULT_LOCAL_MODEL
    local_coordinates: str = "norm1000"
    chatgpt_host_id: str = ""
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
            self.provider = "local"
        if self.openai_auth not in OPENAI_AUTH_MODES:
            self.openai_auth = "chatgpt"
        if self.local_coordinates not in COORDINATE_MODES:
            self.local_coordinates = "norm1000"
        self.openai_model = _text(self.openai_model, DEFAULT_OPENAI_MODEL)
        self.local_model = _text(self.local_model, DEFAULT_LOCAL_MODEL)
        self.local_url = _text(self.local_url, DEFAULT_LOCAL_URL).rstrip("/")
        if not self.chatgpt_host_id:
            import uuid

            # A stable per-PC identifier that Sign in with ChatGPT requires.
            self.chatgpt_host_id = f"urn:uuid:{uuid.uuid4()}"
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
            settings = cls(**values).normalized()
        except (TypeError, ValueError):
            return cls()
        if not raw.get("chatgpt_host_id"):
            try:
                settings.save(path)  # keep the newly made host ID stable
            except OSError:
                pass
        return settings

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
    if provider == "local":
        return True
    return bool(get_api_key(provider) or any(os.environ.get(name) for name in KEY_ENV_VARS[provider]))


def get_secret(name: str) -> str | None:
    try:
        import keyring

        return keyring.get_password(KEYRING_SERVICE, name) or None
    except Exception as exc:
        log.warning("Could not read %s from the credential store: %s", name, exc)
        return None


def set_secret(name: str, value: str | None) -> None:
    import keyring

    if value:
        keyring.set_password(KEYRING_SERVICE, name, value)
    else:
        try:
            keyring.delete_password(KEYRING_SERVICE, name)
        except keyring.errors.PasswordDeleteError:
            pass
