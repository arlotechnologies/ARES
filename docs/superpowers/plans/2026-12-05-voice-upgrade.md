# ARES voice upgrade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Groq Whisper listening with local fallback and a privacy gate, plus Siri/Alexa-style answers with a Wikipedia lookup.

**Architecture:** A new `ares/stt.py` holds the online transcriber (stdlib HTTP, injectable transport) and its cooldown. `VoiceLoop._transcribe` asks it first when allowed and falls back to faster-whisper. Text helpers live in `textutil.py`; `look_up` is a core tool in `tools/web.py`, so it needs no connector switch.

**Tech Stack:** Python 3.12 standard library, with faster-whisper/numpy (already installed) on the voice side. React for one checkbox.

**Spec:** `docs/superpowers/specs/2026-12-05-voice-upgrade-design.md`

## Global Constraints

- Core stays standard-library only; tests never touch the real network (fake transports).
- Groq: `https://api.groq.com/openai/v1/audio/transcriptions`, model `whisper-large-v3-turbo`, timeout 4 s, cooldown 60 s after a failure.
- Endpointing: `SILENCE_END = 1.0`, `MAX_SENTENCE = 30.0`.
- Room speech not addressed to ARES is never sent online.
- Run tests with `%LOCALAPPDATA%\ARES\venv\Scripts\python -X utf8 -m unittest discover -s tests -t .`

## Review Focus

- Groq returns 200 but empty or garbage JSON → treat as failure, fall back locally (stt test `test_bad_json_falls_back`).
- Clip is pure noise and Groq hallucinates "Thank you." → the segment filters drop high no_speech_prob segments (`test_no_speech_segments_dropped`).
- Key exists but the user switched online listening off → never call Groq (`test_disabled_never_calls`).
- A self-correction marker at the very end ("open chrome no wait") → keep the original text, not an empty string (`test_correction_without_tail_keeps_text`).
- Wikipedia returns a disambiguation page → "I couldn't find a clear answer" instead of reading "may refer to" (`test_disambiguation`).

---

### Task 1: Online transcriber `ares/stt.py`

**Files:** Create `ares/stt.py`; Test `tests/test_stt.py`

**Interfaces — Produces:**
- `to_wav(audio, rate=16000) -> bytes` (float32 array or list of floats → 16-bit mono WAV)
- `class OnlineSTT(cfg, transport=None, key_loader=None)` with:
  - `ready() -> bool`: enabled, key present, not cooling down
  - `transcribe(audio, prompt: str | None) -> tuple[str, float] | None`: None means "use local"
- `transport(url, body: bytes, headers: dict, timeout: float) -> dict`

- [ ] Tests:
  - `test_success_returns_text_and_confidence`: the fake returns segments with avg_logprob -0.2 → text joined, confidence ≈ exp(-0.2).
  - `test_disabled_never_calls`
  - `test_no_key_not_ready`
  - `test_error_starts_cooldown`: the transport raises OSError → None; `ready()` is False until 60 s later (injected clock).
  - `test_bad_json_falls_back`
  - `test_no_speech_segments_dropped`
  - `test_language_sent_unless_auto`: multipart contains `name="language"` with `en`, and none for "auto".
- [ ] Implement with multipart/form-data built by hand. Fields: file, model, response_format=verbose_json, temperature=0, prompt, language.
- [ ] Tests pass.

### Task 2: Text helpers (wake aliases, clean-up, speakable)

**Files:** Modify `ares/textutil.py`, `ares/voice.py` (`spoken_summary`); Test `tests/test_speech_text.py`

**Produces:** `clean_speech(text) -> str`; `speakable(text) -> str`. `WAKE` accepts the aliases: ares, aries, aris, aires, ayres, arez, eris, airs.

- [ ] Tests:
  - `has_wake_word("Aries, open chrome")` is True; `normalize("Aries open chrome") == "open chrome"`; "Iris open chrome" has no wake word.
  - `clean_speech("um open uh chrome")` → "open chrome"; "open notepad, no wait, open chrome" → "open chrome"; "scratch that"; `test_correction_without_tail_keeps_text`.
  - `speakable("**Paris** is the capital. See https://x.y 🙂")` → "Paris is the capital. See".
  - `spoken_summary` uses speakable.
- [ ] Implement; tests pass, and the existing router tests still pass.

### Task 3: `look_up` tool and the answer persona

**Files:** Modify `ares/tools/web.py`, `ares/router.py` (`_everyday`), `ares/brain.py` (INTRO, GUIDE, HINTS, EXAMPLES); Test `tests/test_lookup.py`

**Produces:** Tool `look_up(query: str)`, read_only, permission `browser`. `summary_sentences(extract: str, n=2) -> str`. A module-level `_fetch(url) -> dict` that tests patch.

- [ ] Tests:
  - With `_fetch` patched (opensearch → title, summary → extract), it returns the first 2 sentences.
  - `test_disambiguation`; no results → "I couldn't find anything about X."; OSError → a ToolError naming the internet.
  - The router maps "who is sundar pichai" and "tell me about the taj mahal" to look_up. "what is 2+2" still goes to calculate, and "what time is it" to clock.
  - `Brain._system` contains "look_up" and no longer contains "polite and formal".
- [ ] Implement; tests pass.

### Task 4: Wire into the voice loop, config and settings

**Files:** Modify `ares/voice.py`, `ares/config.py` (defaults + upgrade v5), `ares/ui/server.py`, `apps/ui/src/api.ts`, `apps/ui/src/VoiceGuard.tsx`; Test `tests/test_voice_online.py`

**Consumes:** `OnlineSTT`, `clean_speech`.

- [ ] `voice` defaults: `stt_online: True`, `stt_online_model: "whisper-large-v3-turbo"`. `DEFAULTS_VERSION = 5` turns `stt_online` on for old configs.
- [ ] `VoiceLoop._transcribe(audio, command_context=True, online=False)`: when `online` and `self.online.ready()`, try online first, else run local. Local `beam_size=5`. `self.last_engine` is "online" or "local".
- [ ] `_heard`:
  - awake/pending/checking → online=True.
  - Not awake → local first. If addressed to ARES (wake word or quit), re-transcribe online and keep the online text if it is non-empty.
  - Apply `clean_speech` before routing.
- [ ] Tests (fake model + fake OnlineSTT, no audio device):
  - Not-awake unaddressed speech → online never called.
  - Addressed speech → online text used.
  - Awake → online called directly and local not called.
  - Online None → local text used.
- [ ] Server: `/api/voiceguard/settings` accepts `stt_online`, and the guard status includes `stt_online` and `stt_online_ready`. UI checkbox "Online listening (Groq)" with the note line. Rebuild the UI.
- [ ] Full suite passes; `scripts/voice_check.py` runs; one real Groq call on a synthesized clip.
