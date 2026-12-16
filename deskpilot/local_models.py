"""Ollama helpers for the free local provider: is it running, is the model there, download it."""

from __future__ import annotations

import json
from typing import Callable

OLLAMA_DOWNLOAD_URL = "https://ollama.com/download"


class LocalModelError(Exception):
    """A user-facing message about the local model."""


def _http():
    import httpx

    return httpx


def installed_models(base_url: str) -> list[str]:
    httpx = _http()
    try:
        response = httpx.get(f"{base_url}/api/tags", timeout=5)
        response.raise_for_status()
    except httpx.HTTPError:
        raise LocalModelError(
            f"Ollama isn't running at {base_url}. Install it from {OLLAMA_DOWNLOAD_URL} and start it, "
            "or check the address in Settings."
        ) from None
    return [m.get("name", "") for m in response.json().get("models", [])]


def has_model(names: list[str], model: str) -> bool:
    wanted = model if ":" in model else f"{model}:latest"
    return wanted in names or model in names


def check(base_url: str, model: str) -> str:
    """Raises LocalModelError with advice, or returns a short status line."""
    names = installed_models(base_url)
    if not has_model(names, model):
        raise LocalModelError(f"The model {model} isn't downloaded yet. Click Download model in Settings "
                              f"(or run: ollama pull {model}).")
    return f"Ready: {model} on Ollama."


def pull(base_url: str, model: str, progress: Callable[[str], None]) -> None:
    """Download a model, reporting progress text. Blocks until done."""
    httpx = _http()
    try:
        with httpx.stream("POST", f"{base_url}/api/pull", json={"model": model, "stream": True}, timeout=None) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise LocalModelError(f"Download failed: {event['error']}")
                status = event.get("status", "")
                total, done = event.get("total"), event.get("completed")
                if total and done:
                    progress(f"{status}: {done * 100 // total}% of {total / 1e9:.1f} GB")
                elif status:
                    progress(status)
    except httpx.HTTPError:
        raise LocalModelError(f"Couldn't reach Ollama at {base_url}. Is it running?") from None
    progress(f"Downloaded {model}.")
