"""Builds the agent for the chosen provider, and turns API errors into plain messages."""

from __future__ import annotations

from .agent import Agent, AnthropicTransport, RunResult
from .config import PROVIDERS, Settings, get_api_key
from .control import RunControl
from .executor import ComputerExecutor
from .input_control import InputController
from .safety import ActionGuard
from .screen import Screen
from .uia import UIAInspector


def build_agent(settings: Settings, control: RunControl, listener) -> Agent:
    """Must be called on the thread that will run the agent (UI Automation is per thread)."""
    screen = Screen(settings.screenshot_long_edge)
    screen.refresh_geometry()
    executor = ComputerExecutor(screen, InputController(), control)
    inspector = UIAInspector()
    guard = ActionGuard(inspector.element_at, inspector.focused_element,
                        lambda x, y: screen.geometry.to_physical(x, y))
    common = dict(settings=settings, executor=executor, control=control, listener=listener,
                  inspector=inspector, guard=guard)
    if settings.provider == "openai":
        from .openai_agent import OpenAIAgent, OpenAITransport

        return OpenAIAgent(OpenAITransport(get_api_key("openai")), model=settings.openai_model, **common)
    return Agent(transport=AnthropicTransport(get_api_key("claude")), **common)


def run_with_friendly_errors(settings: Settings, control: RunControl, listener, task: str) -> RunResult:
    name = PROVIDERS[settings.provider].split(" (")[0]
    try:
        agent = build_agent(settings, control, listener)
        return agent.run(task)
    except Exception as exc:
        message = friendly_error(exc, name)
        if message is None:
            raise
        return RunResult("error", message)


def friendly_error(exc: Exception, name: str) -> str | None:
    """A plain-language message for a known API error from either SDK, else None."""
    kind = type(exc).__name__
    module = type(exc).__module__.split(".")[0]
    text = str(exc).lower()
    if module not in ("anthropic", "openai"):
        # The Anthropic SDK raises TypeError when it finds no credentials.
        if "api_key" in text or "api key" in text or "authentication method" in text:
            return f"No {name} API key found. Add one in Settings."
        return None
    detail = _api_message(exc)
    if kind == "AuthenticationError":
        return f"The {name} API key was rejected. Add a valid key in Settings."
    if kind == "PermissionDeniedError":
        return f"This {name} API key can't use that model: {detail}"
    if kind == "NotFoundError":
        return f"{name} doesn't recognise that model: {detail}. Check the model in Settings."
    if kind == "RateLimitError":
        return f"{name} rate limit or quota reached: {detail}"
    if kind == "BadRequestError":
        return f"{name} rejected the request: {detail}"
    if kind in ("APIConnectionError", "APITimeoutError"):
        return f"Couldn't reach the {name} API. Check your internet connection."
    if kind in ("APIStatusError", "InternalServerError"):
        return f"{name} API error {getattr(exc, 'status_code', '')}: {detail}"
    if kind == "OpenAIError" or kind == "AnthropicError":
        return f"No {name} API key found. Add one in Settings."
    return None


def _api_message(exc) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error", body)
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return str(exc)
