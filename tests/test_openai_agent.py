"""ChatGPT provider: action translation and the Responses loop against a scripted transport."""

import json

import pytest

from deskpilot.config import Settings
from deskpilot.control import RunControl
from deskpilot.factory import friendly_error
from deskpilot.openai_agent import OpenAIAgent, function_tools, translate_action
from deskpilot.safety import ActionGuard, ElementInfo
from tests.test_agent import Listener, RecordingExecutor, ScriptedTransport


# ---- translation -------------------------------------------------------------------
def test_click_buttons_and_modifiers():
    assert translate_action({"type": "click", "button": "left", "x": 5, "y": 6}) == [
        ("left_click", {"coordinate": [5, 6]})]
    assert translate_action({"type": "click", "button": "right", "x": 1, "y": 2})[0][0] == "right_click"
    assert translate_action({"type": "click", "button": "wheel", "x": 1, "y": 2})[0][0] == "middle_click"
    assert translate_action({"type": "click", "button": "back", "x": 1, "y": 2}) == [("key", {"text": "browser_back"})]
    assert translate_action({"type": "click", "button": "left", "x": 1, "y": 2, "keys": ["SHIFT", "CTRL"]}) == [
        ("left_click", {"coordinate": [1, 2], "text": "shift+ctrl"})]


def test_keypress_names_become_key_combos():
    from deskpilot import keys

    combo = translate_action({"type": "keypress", "keys": ["CTRL", "A"]})[0][1]["text"]
    assert keys.parse_combo(combo) == [keys.VK_CONTROL, ord("A")]
    for openai_name in ["ENTER", "ESC", "ARROWDOWN", "PAGEDOWN", "BACKSPACE", "TAB", "SPACE", "CMD", "DELETE"]:
        combo = translate_action({"type": "keypress", "keys": [openai_name]})[0][1]["text"]
        assert keys.parse_combo(combo), openai_name


def test_scroll_pixels_become_wheel_clicks():
    steps = translate_action({"type": "scroll", "x": 10, "y": 20, "scroll_x": 0, "scroll_y": 300})
    assert steps == [("scroll", {"coordinate": [10, 20], "scroll_direction": "down", "scroll_amount": 3})]
    steps = translate_action({"type": "scroll", "x": 0, "y": 0, "scroll_x": -50, "scroll_y": -120})
    assert [s[1]["scroll_direction"] for s in steps] == ["up", "left"]
    assert all(s[1]["scroll_amount"] >= 1 for s in steps)


def test_drag_type_wait_screenshot_move():
    assert translate_action({"type": "drag", "path": [{"x": 1, "y": 2}, {"x": 3, "y": 4}]}) == [
        ("left_click_drag", {"start_coordinate": [1, 2], "coordinate": [3, 4]})]
    names = [n for n, _ in translate_action({"type": "drag", "path": [[1, 2], [3, 4], [5, 6]]})]
    assert names == ["mouse_move", "left_mouse_down", "mouse_move", "mouse_move", "left_mouse_up"]
    assert translate_action({"type": "type", "text": "hi"}) == [("type", {"text": "hi"})]
    assert translate_action({"type": "wait"}) == [("wait", {"duration": 2})]
    assert translate_action({"type": "screenshot"}) == []
    assert translate_action({"type": "move", "x": 3, "y": 4}) == [("mouse_move", {"coordinate": [3, 4]})]
    with pytest.raises(ValueError):
        translate_action({"type": "teleport"})


def test_function_tools_are_strict_openai_functions():
    tools = {t["name"]: t for t in function_tools()}
    assert set(tools) >= {"ask_user_confirmation", "hand_over_to_user", "list_ui_elements", "click_ui_element"}
    for tool in tools.values():
        assert tool["type"] == "function" and tool["strict"] is True
        params = tool["parameters"]
        assert params["additionalProperties"] is False
        assert set(params["required"]) == set(params.get("properties", {}))


# ---- loop --------------------------------------------------------------------------
def computer_call(call_id, actions, checks=None):
    return {"type": "computer_call", "id": f"cu_{call_id}", "call_id": call_id, "status": "completed",
            "actions": actions, "pending_safety_checks": checks or []}


def message(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def response(rid, output):
    return {"id": rid, "status": "completed", "output": output, "usage": {"input_tokens": 7, "output_tokens": 3}}


def make_agent(responses, listener=None, guard=None, fail_on=None, settings=None):
    control = RunControl()
    executor = RecordingExecutor(control, fail_on=fail_on)
    transport = ScriptedTransport(responses)
    settings = settings or Settings(provider="openai")
    agent = OpenAIAgent(transport, settings, executor, control, listener or Listener(), guard=guard,
                        model=settings.openai_model)
    return agent, transport, executor


def test_request_shape_and_continuation():
    agent, transport, executor = make_agent([
        response("r1", [computer_call("c1", [{"type": "click", "button": "left", "x": 10, "y": 20},
                                            {"type": "type", "text": "hello"}])]),
        response("r2", [message("Typed hello.")]),
    ])
    result = agent.run("type hello")
    assert result.status == "done" and result.summary == "Typed hello."
    first, second = transport.requests
    assert first["model"] == "gpt-6.2-sol"
    assert first["tools"][0] == {"type": "computer"}
    assert "previous_response_id" not in first
    user = first["input"][0]
    assert user["role"] == "user" and user["content"][0]["type"] == "input_text"
    assert user["content"][1]["type"] == "input_image" and user["content"][1]["image_url"].startswith("data:image/png;base64,")
    # Actions ran in order, then one screenshot answered the call.
    assert [c[0] for c in executor.calls] == ["screenshot", "left_click", "type", "screenshot"]
    assert second["previous_response_id"] == "r1"
    out = second["input"][0]
    assert out["type"] == "computer_call_output" and out["call_id"] == "c1"
    assert out["output"]["type"] == "computer_screenshot" and out["output"]["detail"] == "original"
    assert "acknowledged_safety_checks" not in out
    assert result.input_tokens == 14


def test_failed_action_stops_the_call_and_tells_the_model():
    agent, transport, executor = make_agent([
        response("r1", [computer_call("c1", [{"type": "click", "button": "left", "x": 1, "y": 1},
                                            {"type": "type", "text": "never"}])]),
        response("r2", [message("Could not click.")]),
    ], fail_on="left_click")
    agent.run("x")
    assert [c[0] for c in executor.calls] == ["screenshot", "left_click", "screenshot"]
    items = transport.requests[1]["input"]
    assert items[0]["type"] == "computer_call_output"
    note = items[1]["content"][0]["text"]
    assert "failed" in note and "1 action(s) after it" in note


def test_safety_check_acknowledged_only_when_allowed():
    check = {"id": "sc_1", "code": "malicious_instructions", "message": "Page asks for credentials."}
    listener = Listener(approve=True)
    agent, transport, _ = make_agent([
        response("r1", [computer_call("c1", [{"type": "screenshot"}], checks=[check])]),
        response("r2", [message("ok")]),
    ], listener=listener)
    agent.run("x")
    assert listener.asked == ["OpenAI safety check: Page asks for credentials."]
    assert transport.requests[1]["input"][0]["acknowledged_safety_checks"] == [check]

    listener = Listener(approve=False)
    agent, transport, executor = make_agent([
        response("r1", [computer_call("c1", [{"type": "click", "button": "left", "x": 1, "y": 1}], checks=[check])]),
    ], listener=listener)
    result = agent.run("x")
    assert result.status == "stopped" and "didn't allow" in result.summary
    assert [c[0] for c in executor.calls] == ["screenshot"]  # the click never ran
    assert len(transport.requests) == 1


def test_guard_denial_reported_to_model():
    listener = Listener(approve=False)
    guard = ActionGuard(lambda x, y: ElementInfo("Delete", "ButtonControl"), lambda: None, lambda x, y: (int(x), int(y)))
    agent, transport, executor = make_agent([
        response("r1", [computer_call("c1", [{"type": "click", "button": "left", "x": 9, "y": 9}])]),
        response("r2", [message("Okay, nothing deleted.")]),
    ], listener=listener, guard=guard)
    agent.run("clean up")
    assert listener.asked and "Delete" in listener.asked[0]
    assert "left_click" not in [c[0] for c in executor.calls]
    assert "declined" in transport.requests[1]["input"][1]["content"][0]["text"]


def test_function_call_round_trip():
    listener = Listener(approve=True)
    agent, transport, _ = make_agent([
        response("r1", [{"type": "function_call", "call_id": "f1", "name": "ask_user_confirmation",
                         "arguments": json.dumps({"summary": "Send the email"})}]),
        response("r2", [message("Sent.")]),
    ], listener=listener)
    result = agent.run("send")
    assert result.status == "done"
    assert transport.requests[1]["input"] == [{"type": "function_call_output", "call_id": "f1", "output": "approved"}]


def test_bad_function_arguments_return_an_error_output():
    agent, transport, _ = make_agent([
        response("r1", [{"type": "function_call", "call_id": "f1", "name": "click_ui_element", "arguments": "{oops"}]),
        response("r2", [message("ok")]),
    ])
    agent.run("x")
    assert transport.requests[1]["input"][0]["output"].startswith("Error:")


def test_content_filter_is_a_refusal():
    agent, _, _ = make_agent([{"id": "r1", "status": "incomplete", "incomplete_details": {"reason": "content_filter"},
                               "output": []}])
    assert agent.run("x").status == "refused"


def test_friendly_errors():
    class AuthenticationError(Exception):
        pass

    AuthenticationError.__module__ = "openai._exceptions"
    assert "ChatGPT API key was rejected" in friendly_error(AuthenticationError("bad"), "ChatGPT")
    assert friendly_error(TypeError("Could not resolve authentication method"), "Claude").startswith("No Claude API key")
    assert friendly_error(ValueError("something else"), "Claude") is None
