"""Builds the agent for the chosen provider, and turns API errors into plain messages."""

from __future__ import annotations

from .agent import Agent, AnthropicTransport, RunResult
from .config import PROVIDER_SHORT_NAMES, Settings, get_api_key, has_credentials
from .control import RunControl
from .executor import ComputerExecutor
from .platforms import current
from .safety import ActionGuard
from .screen import Screen


def build_agent(settings: Settings, control: RunControl, listener) -> Agent:
    """Must be called on the thread that will run the agent (the inspector is per thread),
    inside the platform's worker_context()."""
    platform = current()
    screen = Screen(settings.screenshot_long_edge, platform.screen_source())
    screen.refresh_geometry()
    executor = ComputerExecutor(screen, platform.inputs(), control)
    inspector = platform.inspector()
    guard = ActionGuard(inspector.element_at, inspector.focused_element,
                        lambda x, y: screen.geometry.to_physical(x, y))
    common = dict(settings=settings, executor=executor, control=control, listener=listener,
                  inspector=inspector, guard=guard)
    if settings.provider == "local":
        from .function_agent import FunctionAgent, OllamaBackend

        backend = OllamaBackend(settings.local_url, settings.local_model, settings.local_coordinates)
        return FunctionAgent(backend, **common)
    if settings.provider == "openai":
        if settings.openai_auth == "chatgpt":
            from .chatgpt_auth import ChatGPTAuth
            from .function_agent import ChatGPTPlanBackend, FunctionAgent

            backend = ChatGPTPlanBackend(ChatGPTAuth(settings.chatgpt_host_id), settings.openai_model)
            return FunctionAgent(backend, **common)
        from .openai_agent import OpenAIAgent, OpenAITransport

        return OpenAIAgent(OpenAITransport(get_api_key("openai")), model=settings.openai_model, **common)
    return Agent(transport=AnthropicTransport(get_api_key("claude")), **common)


def readiness_problem(settings: Settings) -> str | None:
    """Why a task can't start with these settings (a user-facing sentence), or None."""
    if settings.provider == "local":
        from .local_models import LocalModelError, check

        try:
            check(settings.local_url, settings.local_model)
        except LocalModelError as exc:
            return str(exc)
        return None
    if settings.provider == "openai":
        if settings.openai_auth == "chatgpt":
            from .chatgpt_auth import ChatGPTAuth

            session = ChatGPTAuth(settings.chatgpt_host_id).session
            if not session.signed_in:
                return "Sign in with ChatGPT in Settings first."
            if not session.plan_enabled:
                return "Your ChatGPT sign-in doesn't include plan usage. Sign in again, or use an OpenAI API key."
            return None
        return None if has_credentials("openai") else "Add your OpenAI API key in Settings first."
    from .claude_auth import is_signed_in

    if has_credentials("claude") or is_signed_in():
        return None
    return "Sign in to Claude with your browser, or add a Claude API key, in Settings."


def run_with_friendly_errors(settings: Settings, control: RunControl, listener, task: str) -> RunResult:
    name = PROVIDER_SHORT_NAMES[settings.provider]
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
    from .chatgpt_auth import SignInError
    from .function_agent import ProviderError
    from .local_models import LocalModelError

    if isinstance(exc, (ProviderError, SignInError, LocalModelError)):
        return str(exc)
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
