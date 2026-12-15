# PRD: ARES v0.1 — voice and text assistant that operates a Windows laptop

Date: 10 November 2026 | Source: `ARES_Project_Report.md` v0.1 plus the answers below

## Answers this PRD is built on

| # | Question | Answer |
|---|---|---|
| 1 | Scope | All of v0.1: voice, 25 commands, local LLM, UI Automation, builder |
| 2 | Build order | Voice and typed text together from the start |
| 3 | Languages | English, Hindi and Telugu, including mixed speech |
| 4 | Calendar and builder | Keep both |
| 5 | Innovations | Tool retrieval, guaranteed-valid tool calls, self-growing fast path |

## 1. Introduction

ARES is an assistant for Windows 11. The user says "ARES" (or types), gives a command, sees an orb show what the system is doing, confirms the action when needed, and ARES carries it out: open apps and websites, manage files, change settings, keep a calendar, and build small projects.

The problem it solves: controlling a computer takes many clicks across many apps. Voice assistants handle only simple commands, and AI agents that control a computer are slow, heavy or need the cloud. ARES handles common commands with rules (no AI model), and uses a small local model only for requests the rules cannot handle.

Target machine: Intel Core i5-1335U, 16 GB RAM, Intel Iris Xe graphics, about 40 GB free disk. Budget: zero. Team: one builder.

## 2. Goals

- Run the 25 catalogue commands (section 10 of the project report) by voice or typed text.
- Understand commands in English, Hindi, Telugu and mixtures of them.
- Never perform a destructive action without an explicit confirmation, a preview, and a way to undo.
- Handle common commands without the language model (the "fast path").
- Use a local language model, limited to a registered tool list, for everything else (the "slow path").
- Get faster with use: requests the model resolved once become rules.
- Keep all audio and data on the device.

## 3. User stories

Each story is sized for one focused session. "Tests pass" means `python -m unittest discover tests` exits with no failures.

### Epic A — Core (tool registry, router, safety)

#### US-001: Tool registry
**Description:** As a developer, I want every capability registered as a tool with a name, parameters, risk tier and permission, so that nothing runs unless it is on the list.

**Acceptance Criteria:**
- [ ] A tool has: name, description, parameter schema, risk tier, permission name, preview function, run function
- [ ] Arguments are validated against the schema; unknown or wrongly typed arguments are rejected
- [ ] A test fails if any registered tool lacks a risk tier, a preview or example phrases
- [ ] Tests pass

#### US-002: Risk tiers and confirm rules
**Description:** As a user, I want each action handled according to its risk, so that harmless actions are quick and dangerous ones are checked.

**Acceptance Criteria:**
- [ ] Read-only tools run immediately when speech confidence is at least 0.6; below that they ask for one confirmation
- [ ] Reversible tools ask for one confirmation
- [ ] Destructive tools need an explicit yes ("yes", "confirm", "haan", "avunu"); "ok" or "sure" is not accepted
- [ ] A destructive action on more than one item needs a spoken challenge such as "delete 14"
- [ ] The confirm prompt states in plain words what will change
- [ ] Tests pass

#### US-003: Permission switches
**Description:** As a user, I want separate switches for microphone, files, apps, browser, calendar, system settings and builder, all off until I turn them on.

**Acceptance Criteria:**
- [ ] All seven switches default to off
- [ ] A tool whose permission is off is refused with a message naming the switch
- [ ] Switches can be changed only from the permission screen or the console, never by a spoken or typed command
- [ ] Tests pass

#### US-004: Allowed folders
**Description:** As a user, I want file actions limited to folders I choose, so that a mistake cannot reach the rest of my disk.

**Acceptance Criteria:**
- [ ] Every file path argument is resolved and must be inside an allowed folder, otherwise the action is refused
- [ ] Paths using `..` or links to escape an allowed folder are refused
- [ ] Tests pass

#### US-005: Action log
**Description:** As a user, I want a log of everything ARES did, so that I can check it.

**Acceptance Criteria:**
- [ ] Every executed, refused or cancelled action is stored with time, original text, tool, parameters and result
- [ ] The log is stored in a local SQLite file
- [ ] Tests pass

#### US-006: Undo
**Description:** As a user, I want to say "undo" to reverse the last action, so that mistakes are cheap.

**Acceptance Criteria:**
- [ ] Each reversible or destructive tool saves the state needed to reverse it before it acts
- [ ] "undo" reverses the last action; "undo last 3" reverses three, newest first
- [ ] Deleted files go to the Recycle Bin and undo restores them to their original location
- [ ] Tests pass

#### US-007: Hard stop
**Description:** As a user, I want "stop" to cancel everything at once.

**Acceptance Criteria:**
- [ ] "stop", "ruko", "aagu" (and native-script forms) cancel a pending confirmation, a running builder task and current speech
- [ ] Stop fires only when it is the whole utterance; "don't stop the music" does not trigger it
- [ ] Tests pass

#### US-008: Destructive-action limit and dry run
**Description:** As a user, I want a cap on destructive actions per session and a dry-run mode.

**Acceptance Criteria:**
- [ ] After 3 destructive actions (configurable) in one session, further ones are refused until restart
- [ ] In dry-run mode ARES reports what would change and changes nothing
- [ ] Tests pass

#### US-009: Never-by-voice requests
**Description:** As a user, I want requests about passwords, payments and security settings handed back to me.

**Acceptance Criteria:**
- [ ] Such requests are refused with an explanation and are never sent to the language model
- [ ] A web search that merely mentions such a word still works
- [ ] Tests pass

### Epic B — Fast path (router)

#### US-010: Rule router
**Description:** As a user, I want common commands recognised by rules, so that they run without waiting for a model.

**Acceptance Criteria:**
- [ ] Each of the 25 catalogue phrases routes to the correct tool with correct parameters
- [ ] The wake word and polite words ("please", "can you") are stripped before matching
- [ ] Numbers are accepted as digits or English words ("thirty")
- [ ] Tests pass

#### US-011: Hindi, Telugu and mixed commands
**Description:** As a user, I want to speak the way I normally do, mixing Hindi or Telugu with English.

**Acceptance Criteria:**
- [ ] Verb-final forms route correctly, for example "chrome kholo", "chrome open cheyyi", "volume 30 karo"
- [ ] Native-script forms route correctly, for example "क्रोम खोलो", "వాల్యూమ్ 30 కి పెట్టు"
- [ ] Yes, no and stop are understood in all three languages
- [ ] Tests cover at least 20 Hindi or Telugu phrasings
- [ ] Tests pass

#### US-012: "This file", "it", "this window"
**Description:** As a user, I want to refer to the selected file or the current window without naming it.

**Acceptance Criteria:**
- [ ] "this file" resolves to the file selected in File Explorer
- [ ] "it" resolves to the file ARES last touched, or the selection
- [ ] "this window" resolves to the window that was in front before ARES
- [ ] When nothing can be resolved, ARES asks which file instead of guessing
- [ ] Tests pass

#### US-013: "Did you mean"
**Description:** As a user, I want a suggestion when ARES is unsure, instead of a wrong guess.

**Acceptance Criteria:**
- [ ] When no rule matches and the model is unavailable, ARES offers up to two closest example commands
- [ ] Tests pass

#### US-014: Self-growing fast path
**Description:** As a user, I want requests the model resolved once to run instantly next time.

**Acceptance Criteria:**
- [ ] After a model-routed, non-destructive action is confirmed and succeeds, its phrase, tool and parameters are saved as a learned rule
- [ ] The same phrase later routes from the learned rule without calling the model
- [ ] Learned rules still pass through the safety layer
- [ ] Destructive actions are never learned
- [ ] Tests pass

### Epic C — Tools (the 25 commands)

#### US-015: Apps and windows
**Acceptance Criteria:**
- [ ] `open_app` launches only known aliases or apps found in the Start menu; it never runs an arbitrary command string
- [ ] `close_window` shows the window title in its confirm prompt
- [ ] `show_desktop` minimises all windows and undo restores them
- [ ] Tests pass

#### US-016: Browser
**Acceptance Criteria:**
- [ ] `open_url` accepts only http and https addresses
- [ ] `web_search` opens the configured search engine with the query
- [ ] Tests pass

#### US-017: Files
**Acceptance Criteria:**
- [ ] `open_folder`, `read_file`, `create_folder`, `create_file`, `move_file`, `rename_file` work inside allowed folders
- [ ] No tool overwrites an existing file; a number is added to the name instead
- [ ] `delete_files` lists the exact items before confirmation and deletes exactly those
- [ ] Known folders (Documents, Downloads, Desktop) resolve to their real location, including when OneDrive has moved them
- [ ] Tests pass

#### US-018: System settings
**Acceptance Criteria:**
- [ ] `set_volume`, `mute`, `set_brightness`, `set_theme` change the setting and save the previous value for undo
- [ ] `set_font_size` opens the Windows text-size settings page (direct change is not supported in v0.1)
- [ ] `screenshot` saves a PNG and reports its path
- [ ] Tests pass

#### US-019: Calendar and reminders
**Acceptance Criteria:**
- [ ] `calendar_create` understands "today", "tomorrow", weekday names, dates and times, and shows the resolved date and time in the confirm prompt
- [ ] `calendar_read` lists events for today or tomorrow
- [ ] Events are stored locally and exported to an `.ics` file
- [ ] `reminder` fires after the requested delay and survives a restart
- [ ] Tests pass

#### US-020: Builder
**Acceptance Criteria:**
- [ ] `build_project` creates the project from a local template inside the sandbox folder, with no model needed
- [ ] The project path is verified to be inside the sandbox folder before anything is written
- [ ] Each build step is committed to a git repository in the project folder when git is installed
- [ ] An optional coding agent command can be configured; it runs with the project folder as its working directory and is killed by "stop"
- [ ] Tests pass

### Epic D — Brain (local language model)

#### US-021: Model client
**Acceptance Criteria:**
- [ ] ARES talks to a local Ollama server over localhost only
- [ ] When the server is not running, ARES says so and falls back to "did you mean"
- [ ] The model is asked to unload after an idle time (`keep_alive`)
- [ ] Tests pass with a fake server

#### US-022: Tool retrieval
**Acceptance Criteria:**
- [ ] Only the 8 most relevant tools (configurable) are sent to the model
- [ ] When no word of the request matches any tool, all tools are sent instead of a wrong subset
- [ ] Tests pass

#### US-023: Guaranteed-valid tool calls
**Acceptance Criteria:**
- [ ] The model's reply is constrained by a JSON schema, so the tool name is always one from the list or "none"
- [ ] Parameters are filled in a second constrained call and validated again by the registry
- [ ] Text read from files or web pages is never sent to the model as instructions
- [ ] Tests pass

#### US-024: Failed requests become test cases
**Acceptance Criteria:**
- [ ] Every request that could not be routed is saved with the reason
- [ ] Tests pass

### Epic E — Voice loop

#### US-025: Speech to text
**Acceptance Criteria:**
- [ ] Speech is transcribed locally with faster-whisper, with automatic language detection
- [ ] App names and folder names are passed as hint words
- [ ] When the speech package is not installed, typed commands still work and ARES explains how to install it

#### US-026: Wake word and end of speech
**Acceptance Criteria:**
- [ ] Nothing is transcribed until speech is detected, and nothing is acted on unless the transcript starts with "ARES" (the speech model often writes it as "Aries" or "Ares"; all are accepted)
- [ ] For 8 seconds after a command, a follow-up command needs no wake word
- [ ] At least 95% wake detection in a quiet room and fewer than 1 false wake per hour, measured over 10 hours of audio

#### US-027: Spoken replies and barge-in
**Acceptance Criteria:**
- [ ] Replies are spoken with the built-in Windows voice by default
- [ ] Speech stops at once when the user starts speaking
- [ ] ARES does not interrupt itself with its own voice (needs echo cancellation)

### Epic F — Orb and screens

#### US-028: Orb
**Acceptance Criteria:**
- [ ] The orb shows five states: idle, listening, thinking, working, speaking
- [ ] A caption under the orb shows what ARES heard and what it replied
- [ ] A text box accepts typed commands
- [ ] Verify in browser using dev-browser skill

#### US-029: Confirm card
**Acceptance Criteria:**
- [ ] A pending confirmation is shown as a card with the plain-words preview and Yes and No buttons
- [ ] A challenge phrase, when required, is shown and must be typed or spoken
- [ ] Verify in browser using dev-browser skill

#### US-030: Permission screen
**Acceptance Criteria:**
- [ ] Seven switches, all off on first run
- [ ] Allowed folders and the sandbox folder can be set
- [ ] Verify in browser using dev-browser skill

#### US-031: Log viewer
**Acceptance Criteria:**
- [ ] The most recent 100 actions are listed with time, command, tool and result
- [ ] Verify in browser using dev-browser skill

#### US-032: Local-only interface
**Acceptance Criteria:**
- [ ] The interface listens on 127.0.0.1 only
- [ ] Every request needs a session token, so another website cannot send commands
- [ ] Tests pass

### Epic G — UI Automation

#### US-033: In-app actions
**Acceptance Criteria:**
- [ ] ARES can press a named button or menu item in the front window through UI Automation
- [ ] When UI Automation cannot find the control, ARES says so clearly
- [ ] At least 80% success on a fixed set of 20 tasks

### Epic H — Hardening

#### US-034: Benchmark script
**Acceptance Criteria:**
- [ ] `scripts/bench.py` reports median and 95th-percentile routing time over the command test set

#### US-035: Soak test and installer
**Acceptance Criteria:**
- [ ] 8 hours with scheduled commands, no crash and no memory growth
- [ ] A Windows installer and a start-at-login entry

## 4. Functional requirements

- FR-1: The system must accept commands as typed text and as speech, through the same engine.
- FR-2: The system must strip the wake word and polite words before routing.
- FR-3: The system must route a command by trying, in order: hard stop, pending confirmation, undo, rules, learned rules, language model.
- FR-4: The system must run only registered tools, and must validate every argument against the tool's schema.
- FR-5: The system must refuse a tool whose permission switch is off.
- FR-6: The system must refuse any file path outside the allowed folders.
- FR-7: The system must apply the confirm rule of the tool's risk tier (US-002).
- FR-8: The system must move deleted files to the Recycle Bin and never delete permanently.
- FR-9: The system must record every action in the log and every reversible action in the undo list.
- FR-10: The system must cancel everything when the whole utterance is a stop word.
- FR-11: The system must refuse requests about passwords, payments and security settings without sending them to the model.
- FR-12: The system must send the model only the user's own words and the tool list, never text read from files, web pages or the screen.
- FR-13: The system must constrain the model's output with a JSON schema.
- FR-14: The system must save a model-routed, non-destructive, successful command as a learned rule.
- FR-15: The system must understand yes, no, stop and the catalogue commands in English, Hindi and Telugu.
- FR-16: The interface must listen only on 127.0.0.1 and require a session token.
- FR-17: Permission switches must not be changeable by a command.
- FR-18: The builder must write only inside the sandbox folder.
- FR-19: The system must keep working with typed text when speech packages or the model are not installed.

## 5. Non-goals

- No mobile, macOS or Linux version.
- No vision-based (screenshot) control.
- No voice cloning.
- No passwords, payments or security-setting changes by command.
- No Google or Microsoft calendar sign-in in v0.1; the calendar is local with `.ics` export. A provider interface is left for later.
- No paid service of any kind.
- No telemetry.

## 6. Design considerations

- The orb is a web page served on localhost. It can be wrapped in Tauri later without changes; Rust is not installed on the target machine today.
- The caption shows what was heard so a mishearing is caught before anything runs.
- All text from files, window titles and commands is inserted as plain text, never as HTML.

## 7. Technical considerations

- Core language: Python 3.11 or later, standard library only for the core, so it runs with nothing to install.
- Optional packages for voice: `faster-whisper`, `sounddevice`, `numpy` (about 400 MB with the `base` model).
- Language model: Ollama on localhost, model name configurable (default `qwen3:4b`). Ollama is not installed on the target machine today.
- Windows control: PowerShell, Windows APIs through `ctypes`, UI Automation.
- Storage: SQLite in `%LOCALAPPDATA%\ARES`.
- Strings from the user or the model are never pasted into a PowerShell script; they are passed as environment variables.
- The Documents folder on the target machine is inside OneDrive, so deleting there also deletes the cloud copy. The Recycle Bin restore still works locally.
- The builder's "sandbox" is a folder check, not operating-system isolation. An external coding agent that runs shell commands is not contained by it.

## 8. Success metrics

- 25 of 25 catalogue commands route correctly from their example phrase.
- Routing time on the fast path under 50 ms (median), excluding speech recognition.
- Zero destructive actions executed without confirmation across the safety tests.
- At least 90% correct tool choice by the model on a 50-command set.
- Fast-path latency from end of speech to confirm prompt about 1.5 s (median) on the target laptop.
- Peak RAM with speech and model loaded under about 8 GB.

## 9. Open questions

1. Hindi and Telugu rule phrases were written without a native-speaker review. Who will review them?
2. Which calendar account (Google or Microsoft) should the provider interface target first?
3. Which coding agent, if any, should the builder hand off to, given the zero budget?
4. Echo cancellation: is a headset acceptable for v0.1, or must laptop speakers work?
5. The wake word is "ARES". A short word raises the false-wake rate; measure it before choosing a dedicated wake-word model.
