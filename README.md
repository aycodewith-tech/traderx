# ARIA for Windows — AI Agent that drives your PC

A local AI agent that controls your PC like a human would. It reads the screen,
clicks, types, launches apps, reads files, sends messages, runs shell commands —
and asks for confirmation before doing anything that can't be undone.

**Windows only.** This build runs natively on Windows — there is no Termux, no
Android, no ADB, no root, and **no extra CLI helpers to install**. Everything is
done through Windows' own APIs: Win32 mouse/keyboard input, UI Automation,
Windows.Media.Ocr, SAPI speech and PowerShell.

It is a straight port of the macOS build (`arils-mac`): the agent loop, prompts,
memory, providers, planning, subagents and every tool keep their original
behaviour — only the platform layer was rewritten for Windows.


## Installation

```powershell
cd arils-windows

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Optional: faster accessibility tree (falls back to built-in .NET if absent)
pip install uiautomation
```

```
app.py        entry point, web UI, HTTP server
brain.py      prompts, memory, providers, agent loop, subagents
tools.py      Windows tool implementations, plugins, MCP, storage
voice.py      speech-to-text, text-to-speech, voice-only summarising
strategy.py   Strategy Mode (step-gated playbooks) + the journal
tests/        test_strategy.py — 50 tests (store, step gate, journal, HTTP, loop)
README.md     this file
```

Run it: `python app.py` and open <http://127.0.0.1:8791>.
Or double-click `run.bat`.

---

## Requirements

- **Windows 10 or newer** (64-bit).
- **Python 3.8+** (developed and tested on Python 3.15).
- **Windows PowerShell** — ships with Windows; used for the `shell` tool and a
  few system calls.
- Nothing else. Mouse, keyboard, screenshots, OCR, notifications and speech all
  use APIs built into Windows.

### Permissions

Windows needs **no permission prompts** for what ARIA does:

| Capability | How it works on Windows |
| --- | --- |
| Mouse + keyboard | Win32 `SetCursorPos` / `mouse_event` / `keybd_event` |
| Accessibility tree | UI Automation (`uiautomation` package, else .NET `UIAutomationClient`) |
| Screenshots | PIL `ImageGrab`, else `System.Drawing` screen capture |
| OCR (`read_screen`) | `Windows.Media.Ocr` — needs a language pack (English ships by default) |
| Notifications | Shell notification-area balloon |
| Speech (`tts_speak`) | SAPI (`System.Speech.Synthesis`) |

The web UI shows a badge (`Ready ✓`). Click the device bar to see what is
available on this machine.

---

## Running

```powershell
python app.py                        # web UI, opens the browser
python app.py --port 8791            # pick a port
python app.py --no-browser           # don't open the browser
python app.py --headless --input "list the files in ~\Downloads"
python app.py --selftest             # offline self-test, no API key needed
```

Flags: `--port`, `--no-browser`, `--no-shortcut`, `--headless --agent <name>
--input "..."`, `--selftest`.

---

## What it can do on Windows

| Area | Tools | Windows implementation |
| --- | --- | --- |
| Shell | `shell` | Windows PowerShell (`-NoProfile -NonInteractive`, UTF-8) |
| Screen | `screenshot`, `see_screen`, `read_screen`, `screen_size` | `ImageGrab` + `Windows.Media.Ocr` |
| Screen tree | `ui_dump`, `find_element`, `click_text`, `click_element`, `wait_for_element` | UI Automation tree of the foreground window |
| Input | `tap`, `swipe`, `scroll`, `long_press`, `type_text`, `press_key` | Win32 mouse + keyboard (unicode via clipboard paste, `ctrl+c` style combos supported) |
| Apps | `launch_app`, `list_apps`, `force_stop`, `install_app`, `uninstall_app`, `clear_app_data` | Start Menu + registry, `taskkill`, `msiexec`/`Add-AppxPackage`, `%LOCALAPPDATA%` |
| Files | `list_dir`, `read_file`, `write_file`, `search_files` | Python + glob |
| Comms | `send_sms`, `send_whatsapp`, `send_email`, `call_number`, `share_text` | `sms:` / `https://wa.me/` / `mailto:` / `tel:` deep links, clipboard |
| System | `volume_set`, `brightness_get`, `brightness_set`, `wifi_toggle`, `reboot`, `lock_screen`, `wake_screen` | Core Audio COM, WMI brightness, WinRT Radio, `shutdown`, `LockWorkStation` |
| Clipboard | `clipboard_get`, `clipboard_set` | Win32 clipboard API |
| Notify | `notify`, `toast` | notification-area balloon |
| Speech | `tts_speak` | SAPI (`System.Speech.Synthesis`) |
| Info | `device_info`, `battery_status`, `wifi_status` | registry, `GetSystemPowerStatus`, `shutil.disk_usage`, `netsh wlan` |

### Tools that are NOT available on Windows (honest no-ops)

These existed in the Android/macOS builds and have no Windows equivalent;
calling them returns a clear message instead of pretending:

`unlock_screen` (Windows won't let a script type the password/PIN at the lock
screen), `vibrate` (no vibration hardware), and the deleted ADB/root/Android
endpoints (`/api/pair`, `/api/connect` now return an explanatory error).

---

## Features

- **AI BRAIN IMPROVEMENTS** — learns successful tool sequences and reuses them.
- **File attachments** — attach files; the agent can read or view them.
- **Plugins / MCP** — import, edit, delete plugins; add MCP servers; a README
  icon in the Plugins tab explains how to build plugins.
- **Subagents** — in long-term mode the agent can spawn subagents with their own
  context windows (sequentially or in parallel).
- **Adaptive thinking & effort controls** — auto / low / medium / high.
- **Interactive visualizations & app connectors** — charts, mermaid diagrams,
  inline HTML widgets, built-in mini-apps.
- **Continue button** — resume a run that was cut off.
- **Voice** — speech-to-text (browser Web Speech API), text-to-speech,
  language picker, and voice-only summarising of long replies.
- **Round limits** — normal and long-term max rounds in Settings.
- **🎯 Strategy Mode** — your own ordered playbook the agent must follow step
  by step, with evidence; no step can be skipped (see below).
- **📓 Journal** — every strategy step, run outcome and note, recorded
  automatically and readable in the Journal panel.

---

## 🎯 Strategy Mode + 📓 Journal  *(ported from AYT ATM 2.4)*

The trading app's **Strategy Mode** is a *step-gated playbook*: the desk only
acts when every step of the user's plan is satisfied, in order. That is now
the PC agent's strategy feature.

**A strategy is an ordered list of steps you write.** Each step has

| field | meaning |
| --- | --- |
| **text** | what must be done — e.g. *"Create the folder Reports on the Desktop"* |
| **done when** | optional — the proof that the step is really finished |
| **enabled** | switch a step off without deleting it |

Open **🎯** in the header to build one: **＋ Add step**, edit any step,
**↑ / ↓** to reorder, **✕ delete**, then **💾 Save strategy** and
**▶ Activate this strategy**. One strategy is active at a time.

### While a strategy is ACTIVE — the hard gate

1. The steps are injected into the system prompt as an **ordered plan**, and
   the agent is told it is a hard gate, not a suggestion.
2. The agent is given three extra tools: `strategy_status`,
   `strategy_step_done(step_id, evidence)`, `strategy_step_fail(step_id, reason)`.
3. **Step N cannot be completed before step N-1.** `strategy_step_done(2, …)`
   while step 1 is pending is *refused* — exactly like a skipped step in the
   trading playbook.
4. **Evidence is required — and it must be REAL.** Marking a step done with no
   evidence is refused, and so is evidence that does not quote a *successful*
   tool output from this run (the loop records every `ok=True` tool result;
   errors are never recorded, because quoting a failure proves nothing). So if
   a step cannot be done, the only honest option left to the agent is
   `strategy_step_fail`.
5. **The run cannot finish early.** `task_complete` — and a text-only final
   answer — is rejected with a `STRATEGY GATE` message naming the next step,
   whatever the supervisor switches say.
6. A step that **fails** blocks the strategy: the run ends **INCOMPLETE**
   and says which step failed and why. It can be retried and proved later.
7. Pressing **Continue** resumes the same run where it stopped; a new task
   starts the strategy again from step 1.

With **no strategy active** none of this happens: `begin_run()` returns
`None`, no extra tools, no prompt block, no gate — the agent behaves exactly
as it did before this feature existed.

### 📓 Journal

Every transition is appended to `~/.aria/journal.jsonl` as one JSON object per
line — the same idea as the per-mode journal in the trading app:

```
strategy_saved / strategy_activated / run_started /
step_done / step_failed / run_completed / run_incomplete /
task_completed / task_incomplete / note
```

Open **📓** in the header to read it, filter it (**All · Runs · Steps ·
Notes · Strategy**), add a note, or clear it. The agent can write to it too
(`journal_note` / `journal_read`).

### HTTP API (used by the UI)

| method | path | body | does |
| --- | --- | --- | --- |
| GET | `/api/strategies` | — | strategies, active id, last run, strategy journal |
| POST | `/api/strategies/save` | `{id?, name, description, steps:[{text, done_when, enabled}]}` | create / update |
| POST | `/api/strategies/activate` | `{id}` (`""` = deactivate) | activate / deactivate |
| POST | `/api/strategies/delete` | `{id}` | delete |
| GET | `/api/journal?limit=&kind=` | — | journal entries, newest first |
| POST | `/api/journal/add` | `{text}` | add a note |
| POST | `/api/journal/clear` | — | truncate the journal |

### Tests

```powershell
python tests\test_strategy.py
```

52 tests — the store, the step gate (a skip is refused, evidence is
required and must quote a real tool output, a failed step blocks completion),
the journal, the brain wiring,
a scripted agentic loop where a model that tries to call `task_complete`
early is pushed back, and the HTTP endpoints. `python app.py --selftest`
also checks the gate (section `[14]`).

---

## Data

Settings, sessions, learnings, plugins and attachments live in `%USERPROFILE%\.aria\`
(shared with the macOS and Android builds):

```
.aria\settings.json     .aria\sessions.json    .aria\learnings.json
.aria\plugins\          .aria\attachments\     .aria\mcp_servers.json
.aria\shortcuts\aria.cmd
.aria\strategies.json   .aria\journal.jsonl    <- Strategy Mode + journal
```

---

## Known limits

- **Brightness** only works where the display exposes WMI brightness control
  (typically laptops). On desktops `brightness_get` / `brightness_set` return an
  honest "unavailable" message.
- **`wifi_toggle`** uses the WinRT Radio API; it can be refused by policy or by
  missing radio services — the error is reported, not hidden.
- **`wifi_status`** needs a WLAN adapter (`netsh wlan`).
- **`read_screen` OCR** requires a Windows OCR language pack for the languages
  you want to read; `ui_dump` still returns the accessibility text.
- **Not everything is scriptable** — some apps (games, custom-drawn UIs) expose
  no accessibility tree; the agent reports what failed rather than guessing.
- **`uiautomation` is optional** — without it ARIA falls back to .NET
  `UIAutomationClient` through PowerShell, which is slower (≈2-3 s per dump).

## Licence

MIT
