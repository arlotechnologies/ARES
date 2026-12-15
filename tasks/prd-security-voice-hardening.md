# PRD: ARES Security and Voice Hardening

## 1. Introduction

Harden ARES's local control surface and improve the orb voice experience. The work addresses risks found in the existing application: third-party connectors and optional coding agents execute with the user's Windows privileges, local UI endpoints can change high-impact settings, filesystem checks can become stale before an action, and voice processing can delay interruption. The persistent desktop overlay is removed; the orb remains in the ARES application window.

This is a hardening release, not a claim that arbitrary connector code is OS-sandboxed. Windows-level isolation is not included.

## 2. Goals

- Require informed consent before third-party code is started.
- Require explicit approval for every optional coding-agent run and keep that hook disabled by default.
- Reject cross-origin browser requests to state-changing local UI endpoints.
- Recheck permissions and allowed paths immediately before registered tools act.
- Keep voice stop/barge-in responsive during recognition and long-running actions.
- Remove the persistent desktop overlay and its greeting/notification triggers.
- Align package metadata and documentation with shipped behavior.
- Give each project its own Git repository without changing the parent repository.

## 3. User Stories

### US-001: Review third-party connector trust
**Description:** As a user, I want to see what code a connector will start and what access it has before enabling it, so I can make an informed trust decision.

**Acceptance Criteria:**
- [ ] Enabling a third-party Python plugin or MCP server requires a clear confirmation.
- [ ] The confirmation shows its source and exact launch command when available.
- [ ] The confirmation states that connector code runs with the current Windows account's permissions and is not sandboxed by ARES file roots.
- [ ] Built-in ARES connectors keep their current enable flow.
- [ ] On upgrade, previously enabled third-party connectors are disabled until reviewed again.
- [ ] Tests cover consent, refusal, built-in connector behavior, and upgrade migration.
- [ ] For UI changes, verify in browser using the dev-browser skill.

### US-002: Approve optional coding-agent runs
**Description:** As a user, I want to approve each external coding-agent run and see its configured command, so I understand what process will run.

**Acceptance Criteria:**
- [ ] The external agent hook is disabled by default.
- [ ] Each run requires an explicit approval showing the configured command and explaining that the process has the user's normal account access.
- [ ] Declining approval leaves generated template files intact and starts no agent process.
- [ ] Stop still terminates an approved running agent.
- [ ] Tests cover disabled-by-default, approve, decline, and stop behavior.

### US-003: Protect local UI state-changing requests
**Description:** As a user, I want browser requests from unrelated sites rejected, so another page cannot use ARES's local control API.

**Acceptance Criteria:**
- [ ] State-changing requests with a missing, malformed, or non-local Origin are rejected.
- [ ] Requests from the ARES loopback origin with a valid session token continue to work.
- [ ] Non-browser clients without Origin continue to require the session token.
- [ ] Request body length, JSON shape, and endpoint-specific types are validated before state changes.
- [ ] Tests cover foreign origins, malformed origins, missing token, invalid JSON/body shape, and valid local requests.
- [ ] For UI changes, verify in browser using the dev-browser skill.

### US-004: Recheck file access at execution time
**Description:** As a user, I want ARES to verify current permissions and allowed paths immediately before acting, so stale confirmations or changed links cannot bypass its file boundary.

**Acceptance Criteria:**
- [ ] Every registered tool with path parameters is checked against current configured roots immediately before running.
- [ ] Permission revocation between confirmation and execution prevents the action.
- [ ] Paths that resolve outside allowed roots are refused.
- [ ] File operations minimize the time between validation and use and reject unsafe link/path changes where supported.
- [ ] Tests cover path traversal, symlink/junction escapes where supported, and permission changes during confirmation.

### US-005: Improve orb voice interruption and response latency
**Description:** As a user, I want the orb to respond promptly and stop promptly when interrupted, so voice interaction feels reliable.

**Acceptance Criteria:**
- [ ] Existing speech recognition and synthesis models preload when enabled.
- [ ] Voice stop and barge-in remain responsive while a sentence is transcribed or a tool is running.
- [ ] Speech output begins as soon as the first reply sentence is ready.
- [ ] UI state returns from listening/thinking/speaking to idle after stop, microphone disable, and errors.
- [ ] Hardware-independent tests cover interruption, state transitions, and speech event sequencing.
- [ ] Real-microphone latency and recognition quality are measured on target hardware before claiming production readiness.

### US-006: Remove the persistent desktop overlay
**Description:** As a user, I want the desktop bubble/logo removed, so ARES does not leave a floating overlay on the computer.

**Acceptance Criteria:**
- [ ] ARES does not start a persistent or task-triggered desktop overlay.
- [ ] Greeting and completed-action events do not create overlay windows.
- [ ] The orb remains available inside the ARES application window.
- [ ] Obsolete overlay code and settings are removed or safely migrated.
- [ ] Tests confirm startup and action notifications do not create an overlay.

### US-007: Isolate project Git history
**Description:** As a maintainer, I want ARES to have its own repository, so project status and changes do not mix with files in the user profile.

**Acceptance Criteria:**
- [ ] A Git repository exists at the ARES project root.
- [ ] Existing ARES files are preserved.
- [ ] The parent `C:\Users\PC` repository is not modified by ARES commits or initialization.
- [ ] Project-local status reports only ARES files.

### US-008: Align package metadata and documentation
**Description:** As a maintainer, I want installation metadata and documentation to match the actual app, so users can install and assess it accurately.

**Acceptance Criteria:**
- [ ] Required and optional Python dependencies are represented consistently in package metadata and installer configuration.
- [ ] Documented test counts, voice capabilities, connector trust limits, overlay behavior, and installer status match verified behavior.
- [ ] A normal install and the installer build are checked where the local environment supports them.
- [ ] Clean-machine installation and real microphone checks are explicitly marked pending if not verifiable locally.

## 4. Functional Requirements

- **FR-1:** Third-party plugins and MCP connectors must require an informed confirmation before execution and on first enable after migration.
- **FR-2:** Existing third-party connector enables must be invalidated by a one-time configuration migration; built-in connector preferences must remain unchanged.
- **FR-3:** The optional coding-agent command must default to disabled and require per-run approval.
- **FR-4:** The UI server must reject browser-originated state changes unless Origin matches the server's loopback host and port.
- **FR-5:** Token authentication remains mandatory for all API endpoints except the root page and public static assets.
- **FR-6:** API JSON body parsing must reject oversized, malformed, or wrong-shaped payloads with a client error and no state mutation.
- **FR-7:** The engine must revalidate permissions and path-root membership immediately before tool execution, including after confirmation waits.
- **FR-8:** Filesystem path checks must resolve symlinks and Windows junctions before comparing against configured roots.
- **FR-9:** Voice recognition must not block the microphone control path needed to process stop/barge-in.
- **FR-10:** Speech synthesis must start the first response sentence without waiting for later sentences to be generated.
- **FR-11:** Stopping or disabling voice must stop playback and clear transient listening/speaking UI state.
- **FR-12:** The desktop overlay must not start, display on greetings, or display on completed actions; the in-window orb remains.
- **FR-13:** Initialize ARES Git metadata inside the project root without modifying parent repository metadata or history.
- **FR-14:** Documentation and package metadata must accurately reflect verified features, dependencies, test results, and known platform-specific gaps.

## 5. Non-Goals

- No operating-system sandbox for Python plugins, MCP servers, or external coding agents.
- No claim of ChatGPT/Gemini-level voice quality or latency without real-device measurements.
- No new connector features or new AI providers.
- No migration of ARES outside its existing folder.
- No clean-machine or real-microphone results fabricated when those environments are unavailable.

## 6. Design Considerations

- Keep connector confirmation wording concise but explicit about command, source, and Windows account access.
- Reuse the existing permission, confirmation, and event/state patterns where possible.
- The orb should remain usable entirely inside the app window; remove desktop overlay controls from settings if they no longer have a purpose.
- Keep voice interaction compatible with the existing local models and optional dependencies.

## 7. Technical Considerations

- Relevant modules: `ares/ui/server.py`, `ares/connectors.py`, `ares/core.py`, `ares/safety.py`, `ares/tools/files.py`, `ares/tools/builder.py`, `ares/voice.py`, `ares/cli.py`, `ares/overlay.py`, `ares/config.py`, `pyproject.toml`, and installer metadata.
- Configuration migrations must be idempotent and preserve unrelated user settings.
- The current ARES directory is nested inside a Git repository rooted at `C:\Users\PC`; Git operations must be run with explicit project-root scope.
- Python tests use `unittest`; the UI uses TypeScript/Vite.
- Windows-only path and microphone behavior needs Windows validation; mock-based tests are not a substitute for hardware checks.

## 8. Success Metrics

- All targeted security and lifecycle regression tests pass.
- The complete Python unit suite passes without unexpected failures; resource-leak warnings are reviewed.
- UI typecheck and production build pass.
- No persistent desktop overlay appears during startup, greeting, or tool completion.
- Voice interruption latency is measured and reported on target hardware; no unmeasured parity claim is made.
- ARES Git status is confined to the ARES repository.
- Documentation has no stale capability/test-count claims in the changed areas.

## 9. Open Questions

- Can Windows handle-level filesystem operations be used consistently for all supported move, delete, and rename actions, or will some operations retain a documented race window?
- What target hardware and numeric voice interruption/first-audio thresholds should define release acceptance?
- Which installer workflow is available for a clean-machine validation run?
