# DeskPilot

Control your Windows PC by voice or text. Press a shortcut, say or type what you want —
*"open last week's sales export and email it to Priya"* — and DeskPilot does it on your
desktop while you watch. It is powered by Claude's computer use, with a Windows UI
Automation fast path, and it pauses the moment you touch the mouse.

> DeskPilot drives your **real** mouse and keyboard in your signed-in session. Read
> [Safety](#safety) before you use it, and start with low-stakes tasks.

## Features

- **Command bar** — `Ctrl+Alt+Space` opens a floating box; type a task and press Enter.
- **Push-to-talk** — hold `Ctrl+Alt+V`, speak, release. Speech is recognised locally with
  Whisper; audio never leaves your PC and is never saved.
- **Live status bubble** — shows what DeskPilot is doing and why. It is hidden from
  screenshots, so Claude never sees or clicks it.
- **Take over any time** — move the mouse, click or type and DeskPilot pauses and hands
  control back. Press `Esc` twice to stop. `Ctrl+Alt+P` pauses and resumes.
- **Asks before consequential actions** — sending, deleting, buying, submitting, posting,
  accepting terms, changing settings. Claude is told to ask first, and a separate client-side
  check also catches clicks on buttons such as *Send*, *Delete* or *Buy now*.
- **Never types your secrets** — for passwords, card numbers, one-time codes and CAPTCHAs it
  pauses and asks you to do that step.
- **Fast** — reads the foreground window's controls through UI Automation (names and
  positions as text) instead of taking a screenshot for every step, batches actions, and
  sends the first screenshot with the task. Optional Turbo uses Claude Opus fast mode.
- **Private by design** — screenshots stay in memory and are never written to disk. The
  session log is text only and is cleared when you quit.

## Requirements

- Windows 10 (2004 or later) or Windows 11
- Python 3.11+ (to run from source) — or the prebuilt `DeskPilot.exe`
- A Claude API key from the [Claude Console](https://platform.claude.com/), or run
  `ant auth login` once (DeskPilot then picks up that sign-in automatically).
  Usage is billed to that account.

## Install and run

```powershell
git clone <this repo> deskpilot
cd deskpilot
py -3 -m venv .venv
.venv\Scripts\pip install -e .            # core app
.venv\Scripts\pip install -e ".[voice]"   # optional: push-to-talk and spoken replies
.venv\Scripts\deskpilot                   # starts in the system tray
```

On first start DeskPilot asks for your API key. It is stored in **Windows Credential
Manager**, never in a file. You can instead set `ANTHROPIC_API_KEY`.

### One task from a terminal

```powershell
.venv\Scripts\deskpilot-cli --task "Open Notepad and type hello" --mode fast
```

Confirmations and hand-overs are asked in the terminal.

### Build a single .exe

```powershell
.\build.ps1          # dist\DeskPilot.exe
.\build.ps1 -Voice   # also bundles push-to-talk (much larger)
```

## Using it

| Do this | Shortcut |
|---|---|
| New task | `Ctrl+Alt+Space`, or click the tray icon |
| Speak a task | Hold `Ctrl+Alt+V`, release when done |
| Pause / resume | `Ctrl+Alt+P`, or the bubble's Pause button |
| Take over | Just move the mouse or type |
| Stop | `Esc` twice, or the bubble's Stop button |

Tray menu: **New task**, **Stop task**, **Session log**, **Settings**, **Quit**.

### Modes (Settings)

| Mode | Model | Use for |
|---|---|---|
| Fast | Claude Haiku 5.5, low effort | Simple, quick tasks; lowest cost |
| Balanced (default) | Claude Opus 5.5, low effort | Most tasks |
| Thorough | Claude Opus 5.5, high effort | Long or tricky multi-app tasks |

**Turbo** (Opus modes only) turns on fast mode: up to 2.5× faster output at 2× the price.
Other settings: maximum steps per task (default 60), screenshot size (default 1280 px),
the click check for consequential buttons, and voice options.

## Safety

Computer use is powerful. DeskPilot acts as **you**, with your files, browser sessions and
accounts. Recommendations:

- Watch it work. Take over (move the mouse) the moment something looks wrong.
- Start with tasks you can easily undo. Keep **Ask before clicking buttons like Send,
  Delete or Buy** switched on.
- Close windows holding sensitive information you don't want sent to Claude in screenshots.
  For risky experiments, run DeskPilot inside a virtual machine or Windows Sandbox.
- Web pages, emails and documents can contain text that tries to give the AI instructions
  (prompt injection). DeskPilot tells Claude to treat on-screen text as information only,
  and Anthropic's classifiers scan screenshots for this, but neither is a guarantee.
- DeskPilot cannot control windows running as administrator unless it runs as
  administrator itself. Don't run it elevated unless you need to.

What DeskPilot sends to the Claude API: your task, screenshots of your primary monitor,
the names and positions of controls in the foreground window, and Claude's previous steps
in the current task. Nothing is sent when no task is running.

## How it works

```
 hotkey / voice ──► command bar ──► agent thread ───────────────► Claude API
                                     │  ▲                          (computer_toolset_20260801
                                     │  │ screenshots, control       + DeskPilot tools)
                                     ▼  │ lists, action results
                      executor: SendInput mouse/keyboard, mss screenshots, UI Automation
                                     ▲
              low-level hooks: user input → pause, Esc Esc → stop (DeskPilot's own input is tagged)
```

| Module | Role |
|---|---|
| `agent.py` | The loop: request → run every tool call in order → return results with `toolset_name` |
| `executor.py` | The 17 computer actions (click, type, key, scroll, drag, zoom, screenshot, …) |
| `screen.py` | Primary-monitor capture, sized to Claude's image limits; coordinate mapping |
| `uia.py` | UI Automation: named controls of the foreground window |
| `input_control.py`, `keys.py`, `winapi.py` | `SendInput` with a tag on every event; key-name mapping |
| `safety.py` | Consequential-click check; low-level hooks for take-over and double-Esc stop |
| `control.py` | Pause / resume / stop state shared by the agent, the UI and the hooks |
| `controller.py`, `ui/` | Tray, command bar, status bubble, dialogs (PySide6) |
| `voice.py` | Push-to-talk with faster-whisper; spoken replies with Windows SAPI |

## Limitations

- Only the primary monitor is captured and controlled.
- Windows that block synthetic input (UAC prompts, some games and remote-desktop clients)
  can't be controlled.
- UI Automation coverage varies by app. Where it's thin, Claude falls back to screenshots.
- Speech recognition is English only.

## Development

```powershell
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

The tests cover the agent loop (with a scripted API), key parsing, coordinate mapping,
the confirmation check, pause/stop control and settings. They don't call the API or move
the mouse.

## License

MIT — see [LICENSE](LICENSE).
