# DeskPilot

[![Latest release](https://img.shields.io/github/v/release/egiftify-deepak/deskpilot?label=release)](https://github.com/egiftify-deepak/deskpilot/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/egiftify-deepak/deskpilot/total)](https://github.com/egiftify-deepak/deskpilot/releases)
[![License: MIT](https://img.shields.io/github/license/egiftify-deepak/deskpilot)](LICENSE)
![Platform: Windows 10 and 11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)

![Animated walkthrough: a task is typed into the DeskPilot command bar; the status bubble reports each step while DeskPilot finds a sales export and opens Outlook; a dialog asks before clicking Send; the bubble shows Done](docs/demo.gif)

<sub>An animated walkthrough rendered from DeskPilot's own windows by `tools/demo_gif.py`, not a screen recording.</sub>

Control your Windows PC by voice or text. Press a shortcut, say or type what you want —
*"open last week's sales export and email it to Priya"* — and DeskPilot does it on your
desktop while you watch. It runs **free on a local model** by default, or you can connect
**Claude** or **ChatGPT** by signing in with your browser (or with an API key). It adds a
Windows UI Automation fast path, and it pauses the moment you touch the mouse.

> DeskPilot drives your **real** mouse and keyboard in your signed-in session. Read
> [Safety](#safety) before you use it, and start with low-stakes tasks.

## Features

- **Free local model, Claude or ChatGPT** — pick the provider in Settings or from the tray
  menu. Each task uses the provider selected when it starts.
- **Browser sign-in** — connect Claude or ChatGPT by signing in in your browser; API keys
  also work.
- **Command bar** — `Ctrl+Alt+Space` opens a floating box; type a task and press Enter.
- **Push-to-talk** — hold `Ctrl+Alt+V`, speak, release (turn it on in Settings). Speech is
  recognised locally with Whisper; audio never leaves your PC and is never saved. The first
  time, DeskPilot downloads the speech model (about 150 MB).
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

## Screenshots

| | |
|---|---|
| ![Command bar: a text box with a microphone button and a Run button](docs/screenshots/command-bar.png) | ![Status bubble: what DeskPilot is doing, with Pause and Stop buttons](docs/screenshots/status-bubble.png) |
| **Command bar** — `Ctrl+Alt+Space`, type or speak a task | **Status bubble** — what it's doing and why; Pause or Stop at any time |
| ![Confirmation dialog asking before DeskPilot clicks Send in Outlook, with Don't allow and Allow buttons](docs/screenshots/confirm.png) | ![Settings with the free local model selected: Ollama address, model and Check and Download buttons](docs/screenshots/settings-local.png) |
| **Asks first** — before sending, deleting, buying and similar actions | **Free local model** — runs on your PC with Ollama |
| ![Settings with Claude selected: Sign in with browser, API key and mode](docs/screenshots/settings-claude.png) | ![Settings with ChatGPT selected: Sign in with ChatGPT, API key and model](docs/screenshots/settings-chatgpt.png) |
| **Claude** — sign in with your browser or use an API key | **ChatGPT** — sign in with your ChatGPT plan or use an API key |

The screenshots and the walkthrough at the top are rendered from the app's own windows by
`tools/screenshots.py` and `tools/demo_gif.py`; run them again after changing the UI.

## Requirements

- Windows 10 (2004 or later) or Windows 11
- Python 3.11+ (to run from source) — or the prebuilt `DeskPilot.exe`
- One of these:
  - **Free (default):** [Ollama](https://ollama.com/download) and a vision model (Settings →
    Download model fetches `qwen3-vl:8b`, about 6 GB). About 8 GB of free memory; a GPU makes
    it much faster.
  - **Claude:** a [Claude Console](https://platform.claude.com/) account. Sign in with your
    browser (needs Anthropic's [`ant` tool](https://github.com/anthropics/anthropic-cli/releases)
    on your PATH) or paste an API key. Usage is billed to that account.
  - **ChatGPT:** a ChatGPT Plus or Pro plan, using **Sign in with ChatGPT**, or an OpenAI API
    key from the [OpenAI platform](https://platform.openai.com/api-keys) (billed separately).

## Install and run

```powershell
git clone <this repo> deskpilot
cd deskpilot
py -3 -m venv .venv
.venv\Scripts\pip install -e .            # core app
.venv\Scripts\pip install -e ".[voice]"   # optional: push-to-talk and spoken replies
.venv\Scripts\deskpilot                   # starts in the system tray
```

On first start DeskPilot opens Settings so you can choose and set up a provider. API keys
are stored in **Windows Credential Manager**; the ChatGPT sign-in is stored in a file
encrypted with Windows DPAPI; the Claude sign-in is kept by Anthropic's `ant` tool. You can
also set `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`.

### One task from a terminal

```powershell
.venv\Scripts\deskpilot-cli --task "Open Notepad and type hello" --provider local
.venv\Scripts\deskpilot-cli --task "Open Notepad and type hello" --provider claude --mode fast
.venv\Scripts\deskpilot-cli --task "Open Notepad and type hello" --provider openai
```

Confirmations and hand-overs are asked in the terminal.

### Build a single .exe

```powershell
.\build.ps1            # dist\DeskPilot.exe, with push-to-talk
.\build.ps1 -NoVoice   # smaller build without voice
```

To check that a build's voice libraries load (no microphone or download needed):
`DeskPilot.exe --voice-check report.json` writes a JSON report.

## Using it

| Do this | Shortcut |
|---|---|
| New task | `Ctrl+Alt+Space`, or click the tray icon |
| Speak a task | Hold `Ctrl+Alt+V`, release when done |
| Pause / resume | `Ctrl+Alt+P`, or the bubble's Pause button |
| Take over | Just move the mouse or type |
| Stop | `Esc` twice, or the bubble's Stop button |

Tray menu: **New task**, **Stop task**, **AI provider** (Local, Claude or ChatGPT), **Session log**,
**Settings**, **Quit**.

### Providers

| Provider | Connect with | How DeskPilot uses it |
|---|---|---|
| Local model (default, free) | Nothing: runs in Ollama on this PC | DeskPilot's own computer tools over Ollama's chat API; default model `qwen3-vl:8b` |
| Claude | Browser sign-in (`ant auth login`) or API key | Claude's computer toolset (`computer_toolset_20260801`) with the modes below |
| ChatGPT | Sign in with ChatGPT (Plus/Pro plan) | DeskPilot's own computer tools (OpenAI doesn't allow its computer tool on plans) |
| ChatGPT | OpenAI API key | OpenAI's computer tool in the Responses API |

All providers use the same take-over, confirmation and hand-over safety features. With an
OpenAI API key, safety checks that OpenAI attaches to an action are shown to you and the
action runs only if you allow it.

**About the free local model:** it's private and costs nothing, but it is slower and makes
more mistakes than Claude or ChatGPT. It works best on short, simple tasks in apps whose
controls Windows can name (it clicks controls by name through UI Automation where it can).
Qwen3-VL gives screen positions on a 0–1000 scale; if you use a model that gives pixels,
change **Positions** in Settings.

**About Sign in with ChatGPT:** requests count against your ChatGPT plan's limits for
third-party apps, which OpenAI sets. OpenAI may limit which accounts and models can use it.

### Claude modes (Settings)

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

What DeskPilot sends to the provider's API (Anthropic or OpenAI, whichever you selected):
your task, screenshots of your primary monitor,
the names and positions of controls in the foreground window, and Claude's previous steps
in the current task. Nothing is sent when no task is running.

## How it works

```
 hotkey / voice ──► command bar ──► agent thread ───────────────► Claude API or OpenAI API
                                     │  ▲                          (computer tool
                                     │  │ screenshots, control       + DeskPilot tools)
                                     ▼  │ lists, action results
                      executor: SendInput mouse/keyboard, mss screenshots, UI Automation
                                     ▲
              low-level hooks: user input → pause, Esc Esc → stop (DeskPilot's own input is tagged)
```

| Module | Role |
|---|---|
| `agent.py` | Claude loop: request → run every tool call in order → return results with `toolset_name` |
| `openai_agent.py` | ChatGPT loop: run each `computer_call`'s actions in order → reply with a screenshot |
| `function_agent.py` | Function-calling loop for the local model and ChatGPT sign-in (Ollama and plan backends) |
| `chatgpt_auth.py`, `claude_auth.py`, `local_models.py` | Sign in with ChatGPT (PKCE), Claude sign-in via `ant`, Ollama checks and downloads |
| `factory.py` | Builds the agent for the selected provider; readiness checks; plain-language errors |
| `executor.py` | The 17 computer actions (click, type, key, scroll, drag, zoom, screenshot, …) |
| `screen.py` | Primary-monitor capture, sized to Claude's image limits; coordinate mapping |
| `elements.py` | The list of named controls the model reads, from any platform's inspector |
| `keys.py` | Key names (xdotool and OpenAI style) to key codes |
| `safety.py` | Consequential-click check |
| `platforms/` | Everything that touches the operating system, behind one interface (`platforms/base.py`) |
| `platforms/windows/` | `SendInput` with a tag on every event, `mss` screenshots, UI Automation, low-level hooks for take-over and double-Esc stop, `RegisterHotKey`, DPAPI |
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

The tests cover all three agent loops (with scripted APIs), the ChatGPT sign-in flow, key parsing, coordinate mapping,
the confirmation check, pause/stop control and settings. They don't call the API or move
the mouse.

## License

MIT — see [LICENSE](LICENSE).
