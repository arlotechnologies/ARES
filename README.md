# ARES

**First Release** · Windows 11 · Python · React + TypeScript

[Download for Windows](https://github.com/arlotechnologies/ARES/releases/latest) · [Quick start](#run-from-source) · [Developer guide](#developer-workflow) · [AI agent roadmap](#ai-agent-roadmap)

ARES is a voice and text assistant for Windows 11 laptops and desktops. Use it to ask questions, control Windows, organize files, manage a local calendar, and connect supported services. Common commands run through local rules without a language model.

## Platform support

| Platform | Support |
| --- | --- |
| Windows laptop or desktop | Runs the assistant, microphone, spoken replies, browser dashboard, and Windows commands. |
| Phone or tablet | The dashboard adapts to narrow browser windows, with horizontally scrollable tabs and a chat composer at the bottom. Tested in a phone-sized browser viewport. |
| Android | [Download Preview 2](https://github.com/arlotechnologies/ARES/releases/download/android-v2-preview/ARES.apk) · [Setup and build](apps/android/README.md). Standalone app with local Whisper and optional hands-free controls. |
| iOS | No native app or supported remote connection. |

## Features

| Area | What you can do |
| --- | --- |
| Conversation | Use typed chat, browse local history and activity, revise messages, copy replies, and switch between light and dark themes. The Calm orb interface shows voice and assistant activity. |
| Voice | Say “ARES” or tap the orb to start listening. ARES supports follow-up turns, filler cleanup, common wake-word transcription variants, and spoken replies. Optional noise filtering and owner-only voice recognition are available. |
| Speech recognition | Use local Whisper or enable Groq Whisper under **Voice → Hearing**. ARES checks for the wake word locally and can send addressed speech to Groq, with local Whisper as a fallback. English, Hindi and Telugu routing is supported, including some mixed phrases. |
| Spoken replies | Get short, direct answers through Kokoro when configured or Windows speech. Kokoro offers English and Hindi voices. |
| Answers and models | Get time, small talk, Wikipedia summaries, and live answers. Use Ollama, a local OpenAI-compatible backend, or a configured cloud provider. Live web answers require a Groq key. |
| Windows controls | Open apps, folders and websites, adjust volume, brightness and theme, take screenshots, and manage windows. |
| Files | Create notes and folders, read, rename, move and recycle files within allowed folders. Eligible actions can be undone. |
| Planning | Add local calendar events, export them as ICS, set reminders and timers, and request a morning briefing with weather, calendar and headlines. |
| Personal memory | Save and forget facts, set your city, and optionally sync memory with an Obsidian vault. ARES can write conversation and briefing notes to the vault. |
| AI agent team | Ask the team to break a complex question into smaller parts, gather answers from model workers, and combine them into one recommendation. Requires a configured intelligence provider. |
| Builder and learning | Scaffold local to-do, notes and blank-page projects. ARES can learn command mappings and import or export learning packs. External coding agents are opt-in and run with the Windows account's permissions. |
| Connectors | Configure built-in integrations, plugins and trusted MCP servers. Availability and authentication depend on the connector. |

Built-in connectors cover calculator, unit conversion, dictionary, translation, clipboard, system information, processes, power, Windows, timers, weather, news, maps, radio, music, Spotify, YouTube, Google Meet, spreadsheets, Gmail, GitHub, Notion, Discord, Telegram, WhatsApp, LinkedIn and Twitter/X. See [the connector modules](ares/builtin_connectors/) for the exact operations each integration exposes.

## Run from source

Clone the repository and enter the project root before running the commands below.

```powershell
git clone --branch main https://github.com/arlotechnologies/ARES.git
cd ARES
```

Use Python 3.11 or later. Python 3.12 is the recommended starting point for voice on Windows. From the project root in PowerShell:

```powershell
python -m venv .venv
$aresPython = '.\.venv\Scripts\python.exe'
& $aresPython -m pip install -e .
& $aresPython -m ares ui
```

The dashboard opens at `http://127.0.0.1:8765`. Run `& $aresPython -m ares` for the text console.

To enable speech:

```powershell
& $aresPython -m pip install -e '.[voice]'
& $aresPython -m ares ui --voice
```

Enable **Microphone** in Permissions and try “ARES, what time is it?” Configure an optional model in **Intelligence** and enable only the permissions you need.

## Developer workflow

Run each command from the repository root unless a different directory is shown. Use a separate data directory when testing changes to settings, history or tools.

```powershell
& $aresPython -m ares --home .dev-home ui --no-browser --port 8766
```

Open `http://127.0.0.1:8766`. The `--home` option isolates settings, logs and local data from your regular profile. Windows Credential Manager is shared with your Windows account, so use the test suite's credential fixtures for provider tests.

| Change | Start here | Verify |
| --- | --- | --- |
| Add a command | `ares/tools/`, `ares/registry.py`, `ares/router.py` | Add a routing example and check the command's permission and confirmation behavior. |
| Change voice behavior | `ares/voice.py`, `ares/stt.py`, `ares/voiceguard.py` | Run the voice tests and exercise wake, follow-up and fallback. |
| Add a provider or integration | `ares/providers.py`, `ares/connectors.py`, `ares/builtin_connectors/` | Check authentication and error handling with test credentials or fixtures. |
| Change a dashboard screen | `apps/ui/src/` and `ares/ui/server.py` | Rebuild and check desktop and narrow layouts. |
| Change the Windows installer | `installer/ares.iss`, `installer/build.py` | Rebuild and test install, launch and uninstall on Windows. |

### Build the UI and run tests

Use Node.js and npm to rebuild the React and TypeScript dashboard. Vite writes the assets that the Python server and installer use.

```powershell
npm --prefix apps/ui ci
npm --prefix apps/ui run build
& $aresPython -X utf8 -m unittest discover -s tests -t .
```

The [scripts directory](scripts/) contains Windows smoke checks, a router benchmark, a model check and a synthesized speech check. Run `& $aresPython -X utf8 scripts/voice_check.py --mic` with voice dependencies installed to include a microphone level check.

## Build the Windows installer

Install Inno Setup 6 and uv, then run the UI build above and:

```powershell
& $aresPython installer/build.py
```

The build writes `dist/ARES-Setup-<version>.exe`. Setup installs for the current Windows user, provisions Python and voice dependencies, and offers optional launch at sign-in. First-run downloads require internet access. The installer is unsigned. An earlier installer was smoke-tested on Windows 11. The current voice and UI changes still need a fresh installer smoke test and a real-speaker microphone test.

## Permissions and data

ARES validates tool arguments and checks permissions and allowed folders before running tools. Actions can require confirmation, and eligible file deletions use the Recycle Bin. The dashboard binds to loopback and uses a session token. Provider credentials are stored in Windows Credential Manager. Enabling cloud models, online transcription or network connectors sends the relevant request data to those services. History and memory are stored locally by default. A vault in a synced folder can also sync through that folder's provider.

## Project layout

```text
ARES/
├── ares/                       Python application
│   ├── __main__.py, cli.py       Console and dashboard entry points
│   ├── core.py, router.py        Request handling and command matching
│   ├── registry.py, safety.py    Tool schemas, permissions and confirmations
│   ├── brain.py, providers.py    Model selection and provider clients
│   ├── team.py                   AI agent planning, workers and synthesis
│   ├── voice.py, stt.py          Capture, transcription and spoken replies
│   ├── voiceguard.py             Noise filtering and speaker recognition
│   ├── config.py, store.py       Settings and local persistence
│   ├── sessions.py, vault.py     Conversation history and Obsidian integration
│   ├── learning.py               Learned commands and exchange packs
│   ├── desktop.py, winutil.py    Windows application support
│   ├── tools/                    Windows, file, calendar, web and builder tools
│   ├── builtin_connectors/       Optional service integrations
│   └── ui/
│       ├── server.py             Loopback HTTP API and event stream
│       └── static/               Generated dashboard assets
├── apps/ui/
│   ├── src/                      React screens, styles and API client
│   └── public/                   Orb assets and application icon
├── installer/                  Inno Setup script, build tool and assets
├── scripts/                    Benchmarks and smoke checks
├── tests/                      Automated tests
├── tasks/                      Product requirements
├── docs/                       Design notes and implementation plans
├── dist/                       Generated Windows installers (ignored by Git)
├── pyproject.toml               Python package and optional dependencies
└── Start ARES.cmd              Windows launcher
```

A typed command enters through the console or dashboard API. Voice commands first pass through speech detection and transcription. Both paths reach the command engine, which tries local routing before consulting a configured model. Tool requests pass through schema validation and permission checks before execution. The dashboard displays the result, and voice replies can be spoken aloud.

## AI agent roadmap

The first release includes a small, on-demand agent team for complex questions. A configured model plans subtasks, workers answer them, and ARES combines the results. Try “ask the team to compare two approaches to organizing my notes.”

Planned work includes:

- **Specialist agents** for research, coding, planning and personal workflows, with their own tools and permissions.
- **Multi-step workflows** with visible plans, progress, cancellation, and confirmation before actions that modify files or external services.
- **Project-aware coding assistance** that can inspect a workspace, propose changes and run approved checks.
- **Agent quality controls** that show which sources and tools were used and expose failures for debugging.

These are roadmap items. The first release provides the question-answering team and optional builder integrations.

## Contributing

Use a focused branch from `main`. Run the relevant tests, describe the behavior change and verification in your pull request, and attach screenshots for visible UI changes. Keep credentials, local profiles and installer binaries out of commits. Publish Windows binaries through GitHub Releases.
