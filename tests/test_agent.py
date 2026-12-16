"""Agent loop against a scripted transport and a fake executor (no API, no real input)."""

from deskpilot.agent import SKIPPED_COMPUTER, Agent, check_open_target
from deskpilot.config import Settings
from deskpilot.control import RunControl
from deskpilot.executor import ComputerExecutor, ToolOutput
from deskpilot.safety import ActionGuard, ElementInfo
from deskpilot.screen import Geometry


class FakeScreen:
    def __init__(self):
        self.geometry = Geometry(0, 0, 1920, 1080, 1280, 720)

    def capture(self):
        class Shot:
            data_b64, media_type, width, height = "AAAA", "image/png", 1280, 720
        return Shot()


class RecordingExecutor(ComputerExecutor):
    def __init__(self, control, fail_on=None):
        super().__init__(FakeScreen(), inputs=None, control=control)
        self.calls = []
        self.fail_on = fail_on

    def run(self, name, inp):
        self.calls.append((name, inp))
        if name == "screenshot":
            return ToolOutput(image_b64="AAAA")
        if name == self.fail_on:
            return ToolOutput("boom", is_error=True)
        return ToolOutput("OK")


class ScriptedTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def create(self, **kwargs):
        # Snapshot the history: the Claude agent keeps appending to the same list.
        snapshot = dict(kwargs)
        if "messages" in kwargs:
            snapshot["messages"] = [dict(m) for m in kwargs["messages"]]
        self.requests.append(snapshot)
        return self.responses.pop(0)


class Listener:
    def __init__(self, approve=True):
        self.approve = approve
        self.notes, self.actions, self.asked = [], [], []

    def on_status(self, text):
        pass

    def on_note(self, text):
        self.notes.append(text)

    def on_action(self, text):
        self.actions.append(text)

    def ask_confirmation(self, summary):
        self.asked.append(summary)
        return self.approve

    def hand_over(self, instructions):
        pass


def tool_use(id_, name, inp, computer=True):
    block = {"type": "tool_use", "id": id_, "name": name, "input": inp}
    if computer:
        block["toolset_name"] = "computer"
    return block


def reply(content, stop="tool_use"):
    return {"content": content, "stop_reason": stop, "usage": {"input_tokens": 10, "output_tokens": 5}}


def make_agent(responses, settings=None, listener=None, guard=None, fail_on=None):
    control = RunControl()
    executor = RecordingExecutor(control, fail_on=fail_on)
    transport = ScriptedTransport(responses)
    agent = Agent(transport, settings or Settings(), executor, control, listener or Listener(), guard=guard)
    return agent, transport, executor


def test_request_shape_for_opus():
    agent, transport, _ = make_agent([reply([{"type": "text", "text": "All done."}], "end_turn")])
    result = agent.run("open notepad")
    assert result.status == "done" and result.summary == "All done."
    req = transport.requests[0]
    assert req["model"] == "claude-opus-5-5"
    assert req["tools"][0] == {"type": "computer_toolset_20260801"}
    assert req["thinking"] == {"type": "adaptive", "display": "updates"}
    assert req["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in req["betas"]
    assert req["output_config"] == {"effort": "low"}
    assert "speed" not in req
    # The first user turn carries the task text before the screenshot.
    first = req["messages"][0]["content"]
    assert first[0]["type"] == "text" and "open notepad" in first[0]["text"]
    assert first[1]["type"] == "image"


def test_fast_mode_uses_haiku_without_fallbacks_or_display_beta():
    agent, transport, _ = make_agent([reply([{"type": "text", "text": "ok"}], "end_turn")],
                                     settings=Settings(mode="fast", turbo=True))
    agent.run("x")
    req = transport.requests[0]
    assert req["model"] == "claude-haiku-5-5"
    assert "fallbacks" not in req and "betas" not in req and "speed" not in req
    assert req["thinking"] == {"type": "adaptive"}


def test_turbo_sets_speed_on_opus():
    agent, transport, _ = make_agent([reply([{"type": "text", "text": "ok"}], "end_turn")],
                                     settings=Settings(turbo=True))
    agent.run("x")
    assert transport.requests[0]["speed"] == "fast"


def test_batch_results_echo_toolset_name_in_order():
    agent, transport, executor = make_agent([
        reply([
            {"type": "thinking", "thinking": "Opening Start.", "signature": "sig"},
            tool_use("t1", "key", {"text": "super"}),
            tool_use("t2", "type", {"text": "notepad"}),
            tool_use("t3", "screenshot", {}),
        ]),
        reply([{"type": "text", "text": "Notepad is open."}], "end_turn"),
    ])
    result = agent.run("open notepad")
    assert result.status == "done"
    assert [c[0] for c in executor.calls] == ["screenshot", "key", "type", "screenshot"]
    second = transport.requests[1]["messages"]
    # The assistant turn is echoed unchanged, thinking block included.
    assert second[1]["content"][0] == {"type": "thinking", "thinking": "Opening Start.", "signature": "sig"}
    results = second[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2", "t3"]
    assert all(r["toolset_name"] == "computer" for r in results)
    assert results[2]["content"][0]["type"] == "image"
    assert results[0]["content"] == [{"type": "text", "text": "OK"}]


def test_failure_skips_rest_of_batch_with_exact_text():
    agent, transport, executor = make_agent([
        reply([
            tool_use("t1", "left_click", {"coordinate": [1, 2]}),
            tool_use("t2", "type", {"text": "hi"}),
        ]),
        reply([{"type": "text", "text": "Could not click."}], "end_turn"),
    ], fail_on="left_click")
    agent.run("x")
    results = transport.requests[1]["messages"][2]["content"]
    assert results[0]["is_error"] is True
    assert results[1]["is_error"] is True and results[1]["content"][0]["text"] == SKIPPED_COMPUTER
    assert [c[0] for c in executor.calls] == ["screenshot", "left_click"]  # "type" never ran


def test_guard_denial_blocks_the_click():
    listener = Listener(approve=False)
    guard = ActionGuard(lambda x, y: ElementInfo("Send", "ButtonControl"), lambda: None, lambda x, y: (int(x), int(y)))
    agent, transport, executor = make_agent([
        reply([tool_use("t1", "left_click", {"coordinate": [100, 100]})]),
        reply([{"type": "text", "text": "Okay, not sent."}], "end_turn"),
    ], listener=listener, guard=guard)
    agent.run("reply to the email")
    assert listener.asked and "Send" in listener.asked[0]
    assert [c[0] for c in executor.calls] == ["screenshot"]
    result_block = transport.requests[1]["messages"][2]["content"][0]
    assert result_block["is_error"] and "declined" in result_block["content"][0]["text"]


def test_confirmation_tool_approval_covers_the_next_turn():
    listener = Listener(approve=True)
    guard = ActionGuard(lambda x, y: ElementInfo("Send", "ButtonControl"), lambda: None, lambda x, y: (int(x), int(y)))
    agent, transport, executor = make_agent([
        reply([tool_use("c1", "ask_user_confirmation", {"summary": "Send the email to Priya"}, computer=False)]),
        reply([tool_use("t1", "left_click", {"coordinate": [100, 100]})]),
        reply([{"type": "text", "text": "Sent."}], "end_turn"),
    ], listener=listener, guard=guard)
    result = agent.run("send it")
    assert result.status == "done"
    assert listener.asked == ["Send the email to Priya"]  # the guard did not ask a second time
    assert ("left_click", {"coordinate": [100, 100]}) in executor.calls
    confirm_result = transport.requests[1]["messages"][2]["content"][0]
    assert "toolset_name" not in confirm_result
    assert confirm_result["content"][0]["text"] == "approved"


def test_refusal_and_step_limit():
    agent, _, _ = make_agent([reply([], "refusal")])
    assert agent.run("x").status == "refused"

    responses = [reply([tool_use(f"t{i}", "wait", {"duration": 0})]) for i in range(10)]
    agent, _, _ = make_agent(responses, settings=Settings(max_steps=5))
    result = agent.run("x")
    assert result.status == "step_limit" and result.steps == 5


def test_stop_ends_the_run():
    agent, _, _ = make_agent([reply([{"type": "text", "text": "never"}], "end_turn")])
    agent.control.stop()
    assert agent.run("x").status == "stopped"


def test_open_target_rules(tmp_path):
    assert check_open_target("https://example.com")[0]
    assert check_open_target("ms-settings:display")[0]
    assert not check_open_target("file:///C:/Windows/System32/cmd.exe")[0]
    assert not check_open_target("C:/does/not/exist.txt")[0]
    exe = tmp_path / "tool.exe"
    exe.write_bytes(b"")
    assert not check_open_target(str(exe))[0]
    doc = tmp_path / "notes.txt"
    doc.write_text("hi")
    assert check_open_target(str(doc))[0]
    assert check_open_target(str(tmp_path))[0]
