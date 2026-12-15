# ARES

ARES is a voice and text assistant for Windows 11 laptops and desktops. Use it to ask questions, control Windows, organize files, manage a local calendar, and connect supported services. Common commands run through local rules without a language model.

## Platform support

| Platform | Support |
| --- | --- |
| Windows laptop or desktop | Runs the assistant, microphone, spoken replies, browser dashboard, and Windows commands. |
| Phone or tablet | The dashboard adapts to narrow browser windows, with horizontally scrollable tabs and a chat composer at the bottom. Tested in a phone-sized browser viewport. |
| Android and iOS | No native app or supported remote connection. ARES serves its dashboard on the Windows machine's loopback address. |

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
| Builder and learning | Scaffold local to-do, notes and blank-page projects. ARES can learn command mappings and import or export learning packs. External coding agents are opt-in and run with the Windows account's permissions. |
| Connectors | Configure built-in integrations, plugins and trusted MCP servers. Availability and authentication depend on the connector. |

Built-in connectors cover calculator, unit conversion, dictionary, translation, clipboard, system information, processes, power, Windows, timers, weather, news, maps, radio, music, Spotify, YouTube, Google Meet, spreadsheets, Gmail, GitHub, Notion, Discord, Telegram, WhatsApp, LinkedIn and Twitter/X. See [the connector modules](ares/builtin_connectors/) for the exact operations each integration exposes.

## Run from source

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

## Build the UI and run tests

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

| Path | Purpose |
| --- | --- |
| [ares/](ares/) | Command routing, permissions, tools, storage, providers and voice |
| [apps/ui/](apps/ui/) | React dashboard and orb interface |
| [installer/](installer/) | Windows installer and build tooling |
| [tests/](tests/) | Automated tests |
| [scripts/](scripts/) | Smoke checks and benchmarks |
| [tasks/](tasks/) and [docs/](docs/) | Requirements and design notes |
