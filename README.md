# ARES

**Windows 11 · First Release** &nbsp; | &nbsp; **Android · Preview 2**

[Download for Windows](https://github.com/arlotechnologies/ARES/releases/latest) · [Download Android APK](https://github.com/arlotechnologies/ARES/releases/download/android-v2-preview/ARES.apk) · [Android setup](#android-preview-2) · [Windows setup](#run-from-source) · [Developer guide](#developer-workflow) · [AI agent roadmap](#ai-agent-roadmap)

ARES is a voice and text assistant for Windows and Android. Tap the Calm orb, speak a command, or type a question. Both apps handle common commands locally and can use a model provider for more complex questions.

## Platform support

| Platform | Support |
| --- | --- |
| Windows laptop or desktop | Runs the assistant, microphone, spoken replies, browser dashboard, and Windows commands. |
| Windows dashboard | Adapts to narrow browser windows. The server listens on the Windows machine’s loopback address only. |
| Android | [Download Preview 2](https://github.com/arlotechnologies/ARES/releases/download/android-v2-preview/ARES.apk) · [Setup and build](apps/android/README.md). Standalone app with local Whisper and optional hands-free controls. |
| iOS | No native app or supported remote connection. |

## Android Preview 2

[Download ARES.apk](https://github.com/arlotechnologies/ARES/releases/download/android-v2-preview/ARES.apk) · [Release notes](https://github.com/arlotechnologies/ARES/releases/tag/android-v2-preview) · [Build from source](apps/android/README.md)

**Version** `1.0-preview2` · **Size** 87.8 MB · **Android** 8.0+ (API 26) · **Architectures** `arm64-v8a` and `x86_64`

The Android app runs independently of Windows. It shares the desktop particle orb and provider catalog. Settings, notes and conversations stay separate on each device.

### First run

1. Open the APK on your phone and follow the Android installation prompts. On **Meet ARES**, choose the permissions you want and tap **Continue to ARES**. You can change these choices later in **Settings**.
2. In **Talk**, type “what time is it?” or tap the orb or **Speak** and allow microphone access. **Offline Whisper** uses the bundled Whisper tiny model. No API key or model download is needed for local speech recognition.
3. For hands-free use, enable **Listen for Hey ARES** while the app is open. With the phone unlocked, say “Hey ARES, set a timer for 5 minutes.” Listening can continue over other apps and uses battery. Tap **Stop** in the listening notification or switch listening off in **Settings**.
4. Choose **Speech language** (English India, English US, Hindi or Telugu), **Speak replies** and **Dark mode**. Device command matching works best in English. Use **Stop audio** to interrupt a reply and **History** to revisit or clear conversations.

### Voice commands

| Try saying | What happens |
| --- | --- |
| “Open YouTube and search Hi Nana song” → “Play it” | Opens the search results. With voice controls enabled and YouTube visible, ARES tries to select the first recognizable video. |
| “Open WhatsApp and search Akka” | Looks for an exact contact name. Dictate the message when ready, or include it in the first command as shown below. |
| “Open Gmail and write a mail to Vincent” | Asks for the email address, subject and body, then reads back the draft. Say “open draft” to review it in Gmail. |
| “Open notification bar”, “go back”, “go home”, “recent apps” | Uses Android Accessibility navigation actions. |
| “Close the tab” | Looks for a visible **Close tab** control in Chrome. |
| “Decrease volume”, “set volume to 40%”, “increase brightness” | Adjusts media volume or screen brightness. |
| “Turn on flash”, “turn off torch”, “turn on mobile data” | Toggles the flashlight or opens Android’s network controls for you to change data settings. |
| “Open camera”, “open settings”, “open Spotify” | Opens a system screen or installed app. |
| “Directions to Hyderabad”, “search for local museums” | Opens a map or web search. |
| “Dial 12345”, “draft message On my way”, “add event Team lunch” | Opens the dialer, SMS composer or calendar form for review. |
| “Remember buy milk”, “read my notes” | Saves and reads local notes. ARES keeps the latest 40. |

### Review and send a draft

- **WhatsApp** — Say “Open WhatsApp and search Akka and write a message saying I’ll be late for dinner.” Check that the expected chat and message are visible.
- **Gmail** — When asked for an address, say “vincentdurgam at the rate gmail dot com” for `vincentdurgam@gmail.com`. ARES also understands “underscore” and “dash”. Check the spelling before sending.

After ARES prompts you to review the draft, say **“confirm send”** within 45 seconds or **“cancel”** to abandon the pending confirmation. If ARES cannot verify the visible draft, review it and send manually. Cancelling can leave a draft in the other app.

### Optional permissions

| Setting | Why ARES requests it |
| --- | --- |
| Show listening notification | Shows microphone activity and a stop action. |
| Show floating orb and captions | Allows a rotating particle orb and text near the top of the screen over other apps. |
| Allow flashlight access | Grants the camera permission used by the torch. |
| Allow brightness changes | Lets ARES modify the system brightness setting. |
| Enable voice controls | Opens Android Accessibility settings. The service can inspect screen content and interact with controls for navigation, playback and messaging. Enable it only if you want these actions. |

### Groq, other providers and the AI team

In **Settings → AI provider**, choose Groq or another listed provider, enter a supported **Model ID** and your **API key**, then tap **Save key**. Send a question to test the connection. **Remove key** deletes the saved credential for that provider.

Try **“Ask the team to compare two ways to organize my notes.”** ARES asks the selected model to plan up to two questions, answer each in turn, check the findings for gaps and combine them into a short recommendation. Each step uses a separate provider request and can count against your quota.

**Privacy** — ARES stores encrypted API keys on the phone. Chat history and notes use local WebView storage. AI chat can send recent messages and saved notes to your provider. Hands-free listening uses local Whisper. With hands-free mode off, disabling **Offline Whisper** switches tap-to-talk to Android’s speech service, which may process audio online.

**Preview testing** — Installation, startup and offline transcription of a sample recording passed on an Android emulator. Live wake detection, provider calls and third-party app workflows still need physical-device testing. App updates, screen layout and language can affect which controls ARES recognizes.

## Windows features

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

For Android, follow the [APK build instructions](apps/android/README.md). The steps below run the Windows assistant.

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

## Windows permissions and data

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
├── apps/android/                Standalone Android app
│   ├── AndroidManifest.xml       App components and permissions
│   ├── Main.java                 WebView bridge, device actions and provider calls
│   ├── Ear.java                  Microphone service, wake detection and overlay
│   ├── Controls.java, access.xml Accessibility actions and configuration
│   ├── offline.cpp               Native Whisper bridge
│   ├── CMakeLists.txt, native.ps1 Native builds for both architectures
│   └── build.py                  Bundle, package and sign the APK
├── apps/ui/
│   ├── src/                      React screens, styles and API client
│   ├── mobile.jsx, mobile.css    Android screens and styling
│   ├── phoneFlow.mjs             Voice workflows, drafts and AI team
│   └── public/                   Orb assets and application icon
├── installer/                  Inno Setup script, build tool and assets
├── scripts/                    Benchmarks and smoke checks
├── tests/                      Automated tests
├── tasks/                      Product requirements
├── docs/                       Design notes and implementation plans
├── dist/                       Generated installers and android/ARES.apk (ignored)
├── pyproject.toml               Python package and optional dependencies
└── Start ARES.cmd              Windows launcher
```

On Windows, a typed command enters through the console or dashboard API. Voice commands first pass through speech detection and transcription. Both paths reach the command engine, which tries local routing before consulting a configured model. Tool requests pass through schema validation and permission checks before execution. The dashboard displays the result, and voice replies can be spoken aloud.

## AI agent roadmap

The first release includes a small, on-demand agent team for complex questions. A configured model plans subtasks, workers answer them, and ARES combines the results. Try “ask the team to compare two approaches to organizing my notes.”

Planned work includes:

- **Specialist agents** for research, coding, planning and personal workflows, with their own tools and permissions.
- **Multi-step workflows** with visible plans, progress, cancellation, and confirmation before actions that modify files or external services.
- **Project-aware coding assistance** that can inspect a workspace, propose changes and run approved checks.
- **Agent quality controls** that show which sources and tools were used and expose failures for debugging.

These are roadmap items. The first release provides the question-answering team and optional builder integrations.

## Contributing

Use a focused branch from `main`. Run the relevant tests, describe the behavior change and verification in your pull request, and attach screenshots for visible UI changes. Keep credentials, local profiles and installer binaries out of commits. Publish Windows installers and Android APKs through GitHub Releases.
