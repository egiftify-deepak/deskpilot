"""The ChatGPT (OpenAI) provider: OpenAI's computer tool in the Responses API.

The loop: OpenAI returns computer_call items, each with an ordered actions[] list.
DeskPilot runs every action in order on the same executor the Claude provider uses,
then sends back one screenshot per call as computer_call_output. The conversation
continues with previous_response_id, so OpenAI keeps the history server-side.

The DeskPilot tools (UI Automation, confirmation, hand-over, open) are offered as
function tools. Safety checks OpenAI attaches to a call are shown to the user and
acknowledged only if the user allows them.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from .agent import CUSTOM_TOOLS, Agent, RunResult, Transport
from .control import StopRequested
from .executor import ToolOutput

log = logging.getLogger(__name__)

_BUTTONS = {"left": "left_click", "right": "right_click", "wheel": "middle_click", "middle": "middle_click"}
_KEY_ALIASES = {"control": "ctrl", "cmd": "super", "command": "super", "meta": "super", "option": "alt"}
SCROLL_PIXELS_PER_CLICK = 100


class OpenAITransport:
    def __init__(self, api_key: str | None = None):
        import openai

        self._client = openai.OpenAI(api_key=api_key) if api_key else openai.OpenAI()

    def create(self, **kwargs: Any) -> dict:
        response = self._client.responses.create(**kwargs)
        return response.model_dump(mode="json", exclude_none=True)


def function_tools() -> list[dict]:
    tools = []
    for tool in CUSTOM_TOOLS:
        schema = dict(tool["input_schema"])
        schema.setdefault("required", list(schema.get("properties", {})))
        tools.append({
            "type": "function",
            "name": tool["name"],
            "description": tool["description"],
            "parameters": schema,
            "strict": True,
        })
    return tools


def _modifiers(keys: list | None) -> str | None:
    """OpenAI's held keys (["SHIFT", "CTRL"]) -> DeskPilot's modifier text ("shift+ctrl")."""
    if not keys:
        return None
    return "+".join(_KEY_ALIASES.get(str(k).lower(), str(k).lower()) for k in keys)


def _combo(keys: list) -> str:
    """OpenAI keypress (["CTRL", "A"]) -> DeskPilot key combo ("ctrl+a")."""
    if not isinstance(keys, list) or not keys:
        raise ValueError("keypress needs a non-empty keys list")
    names = []
    for key in keys:
        name = str(key)
        lowered = name.lower()
        names.append(_KEY_ALIASES.get(lowered, name if len(name) == 1 else lowered))
    return "+".join("plus" if n == "+" else n for n in names)


def _point(value) -> list[float]:
    if isinstance(value, dict):
        return [value["x"], value["y"]]
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return [value[0], value[1]]
    raise ValueError("each drag point must be {x, y} or [x, y]")


def translate_action(action: dict) -> list[tuple[str, dict]]:
    """One OpenAI action -> DeskPilot computer actions (the Claude toolset's vocabulary)."""
    kind = action.get("type")
    mods = _modifiers(action.get("keys"))
    extra = {"text": mods} if mods else {}
    if kind == "click":
        button = str(action.get("button", "left")).lower()
        if button == "back":
            return [("key", {"text": "browser_back"})]
        if button == "forward":
            return [("key", {"text": "browser_forward"})]
        if button not in _BUTTONS:
            raise ValueError(f"unsupported mouse button {button!r}")
        return [(_BUTTONS[button], {"coordinate": [action["x"], action["y"]], **extra})]
    if kind == "double_click":
        return [("double_click", {"coordinate": [action["x"], action["y"]], **extra})]
    if kind == "move":
        return [("mouse_move", {"coordinate": [action["x"], action["y"]]})]
    if kind == "scroll":
        steps = []
        coordinate = [action.get("x", 0), action.get("y", 0)]
        sy, sx = float(action.get("scroll_y") or 0), float(action.get("scroll_x") or 0)
        if sy:
            steps.append(("scroll", {"coordinate": coordinate, "scroll_direction": "down" if sy > 0 else "up",
                                     "scroll_amount": max(1, min(100, round(abs(sy) / SCROLL_PIXELS_PER_CLICK))), **extra}))
        if sx:
            steps.append(("scroll", {"coordinate": coordinate, "scroll_direction": "right" if sx > 0 else "left",
                                     "scroll_amount": max(1, min(100, round(abs(sx) / SCROLL_PIXELS_PER_CLICK))), **extra}))
        return steps
    if kind == "type":
        return [("type", {"text": action.get("text", "")})]
    if kind == "keypress":
        return [("key", {"text": _combo(action.get("keys"))})]
    if kind == "wait":
        return [("wait", {"duration": 2})]
    if kind == "screenshot":
        return []  # a screenshot is sent after every call anyway
    if kind == "drag":
        path = [_point(p) for p in action.get("path") or []]
        if len(path) < 2:
            raise ValueError("drag needs at least two points")
        if len(path) == 2 and not mods:
            return [("left_click_drag", {"start_coordinate": path[0], "coordinate": path[1]})]
        steps = [("mouse_move", {"coordinate": path[0]})]
        if mods:
            steps.append(("hold_key_down", {"text": mods}))
        steps.append(("left_mouse_down", {}))
        steps += [("mouse_move", {"coordinate": p}) for p in path[1:]]
        steps.append(("left_mouse_up", {}))
        if mods:
            steps.append(("hold_key_up", {"text": mods}))
        return steps
    raise ValueError(f"unsupported action {kind!r}")


class OpenAIAgent(Agent):
    """Same tools, guard, executor and listener as the Claude agent; OpenAI's API shape."""

    def __init__(self, transport: Transport, *args, model: str, **kwargs):
        super().__init__(transport, *args, **kwargs)
        self.model = model
        self._held_mods: list[int] = []

    def _tools(self) -> list[dict]:
        tools: list[dict] = [{"type": "computer"}]
        for tool in function_tools():
            if tool["name"] in ("list_ui_elements", "click_ui_element") and self.inspector is None:
                continue
            tools.append(tool)
        return tools

    def _screenshot_output(self, call_id: str, acknowledged: list[dict]) -> dict:
        shot = self.executor.run("screenshot", {})
        if shot.is_error or not shot.image_b64:
            raise RuntimeError(shot.text or "Could not take a screenshot")
        item: dict = {
            "type": "computer_call_output",
            "call_id": call_id,
            "output": {"type": "computer_screenshot",
                       "image_url": f"data:{shot.media_type};base64,{shot.image_b64}",
                       "detail": "original"},
        }
        if acknowledged:
            item["acknowledged_safety_checks"] = acknowledged
        return item

    def run(self, task: str) -> RunResult:
        result = RunResult(status="error", summary="")
        system = self._system()
        tools = self._tools()
        try:
            self.listener.on_status("Looking at your screen…")
            shot = self.executor.run("screenshot", {})
            content: list[dict] = [{"type": "input_text", "text": f"Task: {task}\n\nThis is the screen right now:"}]
            if shot.image_b64:
                content.append({"type": "input_image", "image_url": f"data:{shot.media_type};base64,{shot.image_b64}",
                                "detail": "original"})
            pending_input: list[dict] = [{"role": "user", "content": content}]
            previous_id: str | None = None

            while True:
                self.control.checkpoint()
                if result.steps >= self.settings.max_steps:
                    result.status = "step_limit"
                    result.summary = (f"Stopped after {result.steps} steps (the limit in Settings). "
                                      "The task may be unfinished.")
                    return result
                result.steps += 1
                self._turn = result.steps
                self.listener.on_status("Thinking…")
                kwargs: dict[str, Any] = {"model": self.model, "instructions": system, "tools": tools,
                                          "input": pending_input}
                if previous_id:
                    kwargs["previous_response_id"] = previous_id
                response = self.transport.create(**kwargs)
                previous_id = response.get("id")
                usage = response.get("usage") or {}
                result.input_tokens += int(usage.get("input_tokens") or 0)
                result.output_tokens += int(usage.get("output_tokens") or 0)

                output = response.get("output") or []
                final_text = self._report_items(output, result)
                calls = [item for item in output if item.get("type") in ("computer_call", "function_call")]
                if not calls:
                    error = response.get("error")
                    if error:
                        result.status = "error"
                        result.summary = str(error.get("message") or error)
                        return result
                    if response.get("status") == "incomplete":
                        reason = (response.get("incomplete_details") or {}).get("reason")
                        if reason == "content_filter":
                            result.status = "refused"
                            result.summary = final_text or "ChatGPT declined this request."
                            return result
                    result.status = "done"
                    result.summary = final_text or "Done."
                    return result

                pending_input = []
                for call in calls:
                    if call["type"] == "function_call":
                        pending_input.append(self._function_call(call, result))
                    else:
                        pending_input.extend(self._computer_call(call, result))
        except StopRequested:
            result.status = "stopped"
            result.summary = "Stopped. You have control."
            return result
        except _Declined as exc:
            result.status = "stopped"
            result.summary = str(exc)
            return result
        finally:
            self._release_held()
            self.executor.release_all()

    def _report_items(self, output: list[dict], result: RunResult) -> str:
        last_text = ""
        for item in output:
            texts: list[str] = []
            if item.get("type") == "message":
                texts = [part.get("text", "") for part in item.get("content") or [] if part.get("type") == "output_text"]
                if any(t.strip() for t in texts):
                    last_text = "\n".join(t.strip() for t in texts if t.strip())
            elif item.get("type") == "reasoning":
                texts = [part.get("text", "") for part in item.get("summary") or []]
            for text in texts:
                if text.strip():
                    result.log.append(text.strip())
                    self.listener.on_note(text.strip())
        return last_text

    def _function_call(self, call: dict, result: RunResult) -> dict:
        try:
            arguments = json.loads(call.get("arguments") or "{}")
            if not isinstance(arguments, dict):
                raise ValueError("arguments must be an object")
            block = {"id": call["call_id"], "name": call.get("name", ""), "input": arguments}
            output = self._dispatch(block, is_computer=False)
        except StopRequested:
            raise
        except Exception as exc:
            log.exception("Function %s failed", call.get("name"))
            output = ToolOutput(f"{call.get('name')} failed: {exc}", is_error=True)
        result.actions += 1
        text = output.text or "OK"
        return {"type": "function_call_output", "call_id": call["call_id"],
                "output": f"Error: {text}" if output.is_error else text}

    def _computer_call(self, call: dict, result: RunResult) -> list[dict]:
        acknowledged = self._safety_checks(call.get("pending_safety_checks") or [])
        actions = call.get("actions")
        if actions is None and call.get("action"):
            actions = [call["action"]]
        problem = ""
        for index, action in enumerate(actions or []):
            try:
                steps = translate_action(action)
            except (KeyError, ValueError, TypeError) as exc:
                problem = f"Action {index + 1} ({action.get('type')}) was not run: {exc}."
                break
            for name, inp in steps:
                output = self._run_step(name, inp)
                result.actions += 1
                if output.is_error:
                    problem = f"Action {index + 1} ({action.get('type')}) failed: {output.text}."
                    break
            if problem:
                remaining = len(actions) - index - 1
                if remaining:
                    problem += f" The {remaining} action(s) after it in that call were not run."
                break
        items = [self._screenshot_output(call["call_id"], acknowledged)]
        if problem:
            items.append({"role": "user", "content": [{"type": "input_text", "text": problem}]})
        return items

    def _run_step(self, name: str, inp: dict) -> ToolOutput:
        if name in ("hold_key_down", "hold_key_up"):
            if name == "hold_key_down":
                self._held_mods = self.executor.inputs.press_combo(inp["text"])
            else:
                self._release_held()
            return ToolOutput("OK")
        return self._computer(name, inp)

    def _release_held(self) -> None:
        if self._held_mods:
            try:
                self.executor.inputs.release_keys(self._held_mods)
            finally:
                self._held_mods = []

    def _safety_checks(self, checks: list[dict]) -> list[dict]:
        acknowledged = []
        for check in checks:
            message = check.get("message") or check.get("code") or "OpenAI flagged the next action for review."
            if not self._confirm(f"OpenAI safety check: {message}"):
                raise _Declined("Stopped: you didn't allow an action that OpenAI flagged for review.")
            acknowledged.append({k: check[k] for k in ("id", "code", "message") if check.get(k) is not None})
        return acknowledged


class _Declined(Exception):
    pass

