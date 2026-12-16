"""The function-calling agent (local model and ChatGPT sign-in) and its backends."""

import json

from deskpilot.config import Settings
from deskpilot.control import RunControl
from deskpilot.function_agent import (
    KEEP_SCREENSHOTS,
    SKIPPED,
    AssistantTurn,
    ChatGPTPlanBackend,
    FunctionAgent,
    OllamaBackend,
    ToolCall,
    tool_specs,
)
from deskpilot.safety import ActionGuard, ElementInfo
from tests.test_agent import Listener, RecordingExecutor


class ScriptedBackend:
    def __init__(self, turns, coordinates="norm1000"):
        self.turns = list(turns)
        self.coordinates = coordinates
        self.histories = []

    def turn(self, system, history, tools):
        self.system = system
        self.tools = tools
        self.histories.append([dict(e) for e in history])
        return self.turns.pop(0)


def call(name, **args):
    return ToolCall(id=f"id_{name}", name=name, arguments=args, raw_arguments=json.dumps(args))


def make(turns, coordinates="norm1000", listener=None, guard=None, fail_on=None):
    control = RunControl()
    executor = RecordingExecutor(control, fail_on=fail_on)
    backend = ScriptedBackend(turns, coordinates)
    agent = FunctionAgent(backend, Settings(), executor, control, listener or Listener(), guard=guard)
    return agent, backend, executor


def test_norm1000_coordinates_map_to_screenshot_pixels():
    agent, backend, executor = make([
        AssistantTurn(text="Clicking Start.", tool_calls=[call("click", x=500, y=1000, button="left", double=False)]),
        AssistantTurn(text="Done."),
    ])
    result = agent.run("open start")
    assert result.status == "done" and result.summary == "Done."
    assert ("left_click", {"coordinate": [640.0, 720.0]}) in executor.calls  # 1280x720 screenshot
    assert "0 to 1000" in backend.system


def test_pixel_coordinates_pass_through():
    agent, backend, executor = make([
        AssistantTurn(tool_calls=[call("click", x=100, y=50, button="right", double=False)]),
        AssistantTurn(text="ok"),
    ], coordinates="pixels")
    agent.run("x")
    assert ("right_click", {"coordinate": [100.0, 50.0]}) in executor.calls
    assert "1280x720" in backend.system


def test_screenshot_attached_after_actions_and_pruned():
    turns = [AssistantTurn(tool_calls=[call("type_text", text=f"t{i}")]) for i in range(4)] + [AssistantTurn(text="ok")]
    agent, backend, executor = make(turns)
    agent.run("x")
    last = backend.histories[-1]
    images = [e for e in last if e["role"] == "user" and e.get("images")]
    assert len(images) == KEEP_SCREENSHOTS
    assert any("[older screenshot removed]" in e["text"] for e in last if e["role"] == "user")
    # Each turn's tool result precedes the screenshot that follows it.
    assert [e["role"] for e in last[1:4]] == ["assistant", "tool", "user"]


def test_failure_skips_remaining_calls():
    agent, backend, executor = make([
        AssistantTurn(tool_calls=[call("press_keys", keys="ctrl+s"), call("type_text", text="never")]),
        AssistantTurn(text="ok"),
    ], fail_on="key")
    agent.run("x")
    tools = [e for e in backend.histories[1] if e["role"] == "tool"]
    assert tools[0]["content"].startswith("Error:")
    assert tools[1]["content"] == SKIPPED
    assert "type" not in [c[0] for c in executor.calls]


def test_bad_json_arguments_are_reported():
    bad = ToolCall(id="b", name="click", arguments=None, raw_arguments="{oops")
    agent, backend, _ = make([AssistantTurn(tool_calls=[bad]), AssistantTurn(text="ok")])
    agent.run("x")
    tool = [e for e in backend.histories[1] if e["role"] == "tool"][0]
    assert "valid JSON" in tool["content"]


def test_guard_still_asks_before_risky_clicks():
    listener = Listener(approve=False)
    guard = ActionGuard(lambda x, y: ElementInfo("Buy now", "ButtonControl"), lambda: None, lambda x, y: (int(x), int(y)))
    agent, backend, executor = make([
        AssistantTurn(tool_calls=[call("click", x=10, y=10, button="left", double=False)]),
        AssistantTurn(text="Not bought."),
    ], listener=listener, guard=guard)
    agent.run("buy it")
    assert listener.asked and "Buy now" in listener.asked[0]
    assert "left_click" not in [c[0] for c in executor.calls]


def test_tool_specs_are_complete_and_strict_compatible():
    names = {t["name"] for t in tool_specs()}
    assert {"take_screenshot", "click", "type_text", "press_keys", "scroll", "drag", "wait",
            "list_ui_elements", "click_ui_element", "ask_user_confirmation", "hand_over_to_user"} <= names
    for spec in tool_specs():
        params = spec["parameters"]
        assert params["additionalProperties"] is False
        assert set(params["required"]) == set(params.get("properties", {}))


def history_sample():
    c = ToolCall("c1", "click", {"x": 1, "y": 2, "button": "left", "double": False}, '{"x":1}')
    return [
        {"role": "user", "text": "Task: x", "images": ["AAAA"]},
        {"role": "assistant", "text": "Clicking.", "tool_calls": [c]},
        {"role": "tool", "id": "c1", "name": "click", "content": "OK"},
    ]


def test_ollama_message_conversion():
    msgs = OllamaBackend.messages("SYS", history_sample())
    assert msgs[0] == {"role": "system", "content": "SYS"}
    assert msgs[1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert msgs[2]["tool_calls"][0]["function"]["name"] == "click"
    assert msgs[3] == {"role": "tool", "tool_call_id": "c1", "content": "OK"}


def test_chatgpt_plan_input_items_and_parse():
    items = ChatGPTPlanBackend.input_items(history_sample())
    assert items[0]["role"] == "user" and items[0]["content"][1]["type"] == "input_image"
    assert items[1] == {"role": "assistant", "content": "Clicking."}
    assert items[2]["type"] == "function_call" and items[2]["call_id"] == "c1"
    assert items[3] == {"type": "function_call_output", "call_id": "c1", "output": "OK"}
    assert not any(i.get("role") == "system" for i in items)  # rejected on plan usage

    turn = ChatGPTPlanBackend.parse({"status": "completed", "output": [
        {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Looking for Start."}]},
        {"type": "function_call", "call_id": "f1", "name": "press_keys", "arguments": '{"keys": "super"}'},
    ], "usage": {"input_tokens": 5, "output_tokens": 2}})
    assert turn.tool_calls[0].arguments == {"keys": "super"}
    assert turn.notes == ["Looking for Start."] and turn.input_tokens == 5


def test_chatgpt_plan_request_flags():
    class FakeAuth:
        def access_token(self):
            return "tok"

    class Event:
        def __init__(self, type_, response=None):
            self.type, self.response = type_, response

    class Final:
        def model_dump(self, **kw):
            return {"status": "completed", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "Done."}]}]}

    captured = {}

    class Responses:
        def create(self, **kwargs):
            captured.update(kwargs)
            return iter([Event("response.created"), Event("response.completed", Final())])

    class Client:
        responses = Responses()

    backend = ChatGPTPlanBackend(FakeAuth(), "gpt-6.2-sol", client_factory=lambda token: Client())
    turn = backend.turn("SYS", history_sample(), tool_specs())
    assert turn.text == "Done."
    assert captured["store"] is False and captured["stream"] is True
    assert captured["instructions"] == "SYS"
    assert "previous_response_id" not in captured and "truncation" not in captured
    assert all(t["type"] == "function" and t["strict"] for t in captured["tools"])
