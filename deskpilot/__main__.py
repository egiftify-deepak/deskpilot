"""`python -m deskpilot` starts the tray app; `python -m deskpilot --task "..."` runs one task in the console."""

from __future__ import annotations

import argparse
import logging
import sys
import threading

from .config import MODES, PROVIDERS, Settings
from .platforms import UnsupportedPlatform, current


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


def run_console(task: str, mode: str | None, provider: str | None) -> int:
    from .control import RunControl
    from .factory import run_with_friendly_errors

    settings = Settings.load()
    if mode:
        settings.mode = mode
    if provider:
        settings.provider = provider
    control = RunControl()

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
    from .factory import readiness_problem

    label = {
        "claude": settings.mode_spec.label,
        "openai": f"ChatGPT, {settings.openai_model}",
        "local": f"Local model, {settings.local_model}",
    }[settings.provider]
    problem = readiness_problem(settings)
    if problem:
        print(problem)
        return 1
    platform = current()
    monitor = platform.input_monitor(control)
    monitor.start()
    try:
        print(f"▶ {task}  ({label}; Esc twice to stop)")
        with platform.worker_context():
            result = run_with_friendly_errors(settings, control, ConsoleListener(), task)
    finally:
        monitor.stop()
    print(f"\n■ {result.status}: {result.summary}")
    print(f"  {result.steps} steps, {result.actions} actions, "
          f"{result.input_tokens:,} input / {result.output_tokens:,} output tokens")
    return 0 if result.status == "done" else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="deskpilot", description=__doc__)
    parser.add_argument("--task", help="Run one task in this console instead of starting the tray app.")
    parser.add_argument("--provider", choices=list(PROVIDERS), help="local (free), claude or openai (ChatGPT) for this run.")
    parser.add_argument("--mode", choices=list(MODES), help="Claude mode for this run.")
    parser.add_argument("--voice-check", metavar="REPORT.json",
                        help="Check that the voice libraries load, write a JSON report, and exit.")
    args = parser.parse_args()
    if args.voice_check:
        import json

        from .voice import voice_check

        report = voice_check()
        with open(args.voice_check, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
        return 0 if report["ok"] else 1
    if not args.task:
        from .app import main as app_main

        return app_main()
    logging.basicConfig(level=logging.WARNING)
    try:
        platform = current()
    except UnsupportedPlatform as exc:
        print(exc, file=sys.stderr)
        return 1
    platform.prepare_process()
    return run_console(args.task, args.mode, args.provider)


if __name__ == "__main__":
    sys.exit(main())
