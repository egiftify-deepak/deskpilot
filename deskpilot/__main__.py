"""`python -m deskpilot` starts the tray app; `python -m deskpilot --task "..."` runs one task in the console."""

from __future__ import annotations

import argparse
import logging
import sys
import threading

from . import winapi
from .config import MODES, Settings, get_api_key


class ConsoleListener:
    def on_status(self, text: str) -> None:
        pass

    def on_note(self, text: str) -> None:
        print(f"  {text}")

    def on_action(self, text: str) -> None:
        print(f"    · {text}")

    def ask_confirmation(self, summary: str) -> bool:
        answer = input(f"\nDeskPilot wants to: {summary}\nAllow? [y/N] ").strip().lower()
        return answer in ("y", "yes")

    def hand_over(self, instructions: str) -> None:
        print(f"\nYour turn: {instructions}")
        input("Press Enter here when you're done… ")


def run_console(task: str, mode: str | None) -> int:
    from .agent import Agent, AnthropicTransport
    from .control import RunControl
    from .executor import ComputerExecutor
    from .input_control import InputController
    from .safety import ActionGuard, SafetyMonitor
    from .screen import Screen
    from .uia import UIAInspector

    settings = Settings.load()
    if mode:
        settings.mode = mode
    control = RunControl()
    listener = ConsoleListener()

    def wait_for_resume():
        input("Press Enter here to resume… ")
        control.resume()

    def on_change(event, reason):
        # Called from the input-hook thread: never block here.
        if event == "paused":
            print(f"\nPaused: {reason}")
            threading.Thread(target=wait_for_resume, daemon=True).start()
        elif event == "stopped":
            print("\nStopping…")

    control.on_change = on_change
    screen = Screen(settings.screenshot_long_edge)
    screen.refresh_geometry()
    inspector = UIAInspector()
    agent = Agent(
        transport=AnthropicTransport(get_api_key()),
        settings=settings,
        executor=ComputerExecutor(screen, InputController(), control),
        control=control,
        listener=listener,
        inspector=inspector,
        guard=ActionGuard(inspector.element_at, inspector.focused_element,
                          lambda x, y: screen.geometry.to_physical(x, y)),
    )
    monitor = SafetyMonitor(control)
    monitor.start()
    try:
        print(f"▶ {task}  ({settings.mode_spec.label}; Esc twice to stop)")
        result = agent.run(task)
    finally:
        monitor.stop()
    print(f"\n■ {result.status}: {result.summary}")
    print(f"  {result.steps} steps, {result.actions} actions, "
          f"{result.input_tokens:,} input / {result.output_tokens:,} output tokens")
    return 0 if result.status == "done" else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="deskpilot", description=__doc__)
    parser.add_argument("--task", help="Run one task in this console instead of starting the tray app.")
    parser.add_argument("--mode", choices=list(MODES), help="Override the mode from Settings for this run.")
    args = parser.parse_args()
    if not args.task:
        from .app import main as app_main

        return app_main()
    logging.basicConfig(level=logging.WARNING)
    if not winapi.IS_WINDOWS:
        print("DeskPilot runs on Windows only.", file=sys.stderr)
        return 1
    winapi.enable_dpi_awareness()
    return run_console(args.task, args.mode)


if __name__ == "__main__":
    sys.exit(main())
