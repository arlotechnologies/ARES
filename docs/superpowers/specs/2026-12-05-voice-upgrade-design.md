# ARES voice upgrade: Wispr-quality listening, Siri/Alexa-quality answers

Date: 2026-12-05. Size: a small change (short design).

## Intent

The owner wants ARES to hear every word correctly, the way Wispr Flow does, and to answer
the way Siri and Alexa do: short, natural and right.

## What holds it back today

- Speech to text is local `base.en` Whisper with `beam_size=1`: fast, but it gets many words wrong.
- A sentence ends after 0.7 s of quiet and is cut at 12 s, so pausing mid-thought cuts the owner off.
- The wake word must be transcribed exactly as "ares". Whisper often writes "Aries" and similar
  spellings, and then ARES ignores the owner.
- The model is told to answer "polite and formal" and cannot look facts up. Weather and news already work.

## Approaches

1. **Groq Whisper online, local Whisper as backup.** Picked by the owner. Groq's `whisper-large-v3-turbo`
   is the same kind of model Wispr Flow uses: about 0.3 s, very accurate, on the free tier, and ARES
   already stores a Groq key. The trade-off is that voice clips leave the laptop.
2. Local only, upgraded to `small` Whisper: private, but clearly less accurate, 1.5-3 s per sentence on this
   i5-1335U, and a 250-480 MB download onto a disk with 12 GB free. Not picked.
3. Browser speech recognition (Web Speech API): free, but it only works in the browser window, sends audio
   to Google, and ARES's voice loop runs in Python. Ruled out.

## Design

### Listening

- **New `ares/stt.py`.** It packs a clip as 16 kHz mono 16-bit WAV in memory and posts it to Groq's
  `/audio/transcriptions` endpoint with `model=whisper-large-v3-turbo`, `response_format=verbose_json`,
  `temperature=0`, the existing hint prompt, and `language` taken from `voice.language` (left out when it is
  "auto"). It returns `(text, confidence)` the way the local path does, applying the same per-segment
  no-speech and compression filters. It uses the standard library only (`urllib`, `wave`) and the key from
  `providers.load_key("groq")`, whichever engine answers questions.
- **Fallback.** No key, no internet, an HTTP error, or more than 4 s without an answer: ARES transcribes
  the same clip locally. After a failure, online listening is skipped for 60 s so that being offline does
  not add a delay to every sentence. A 429 (rate limit) also falls back.
- **Privacy gate (my call).** Room speech that is not addressed to ARES stays on the laptop:
  - When ARES is not awake, the clip is transcribed locally first, just to check for the wake word.
  - Only if it is addressed to ARES is it sent to Groq for the accurate transcript, which costs about 0.4 s.
  - When ARES is already awake (follow-up window, tap on the orb, a pending yes/no), clips go straight to Groq.
  - This also keeps usage well inside Groq's free limits.
- **Local path made more accurate.** Use `beam_size=5` on local Whisper (measure the cost; fall back to 3 if
  it adds more than about 0.4 s).
- **Wake word.** `has_wake_word` and `normalize` also accept common mis-hearings at the start of a sentence:
  aries, aris, aires, ayres, arez, eris, "hey aries" and similar. Not "Iris" or "Harris", which are real
  names and would cause false wakes.
- **Endpointing.** The end-of-sentence pause goes from 0.7 s to 1.0 s, and the maximum length from 12 s to
  30 s, so the owner can pause and speak longer requests.
- **Dictation clean-up (`textutil.clean_speech`).** Drops the fillers um, uh, er, erm, hmm and mm. For an
  explicit self-correction ("…, no wait, …", "scratch that", "sorry, I mean"), it keeps only what follows.
  Plain "I mean" is not treated as a correction.
- **Settings.** `voice.stt_online` (default true) and `voice.stt_online_model`. A checkbox, "Online listening
  (Groq)", sits in the existing Voice settings panel next to the noise filter, with one line saying clips
  addressed to ARES are sent to Groq. A defaults upgrade turns it on for existing configs.

### Answers

- **New persona in `brain.INTRO`.** Answer like a great voice assistant:
  - Lead with the answer itself, warm and natural, usually one sentence and at most three.
  - Say numbers and units the way they are spoken.
  - No lists, markdown, links or emoji.
  - For live or factual things it is unsure of, use a tool (look_up, weather_now, news_headlines,
    web_search) instead of guessing.
  - This replaces "polite and formal".
- **New `look_up(query)` tool.** A free Wikipedia lookup with no key:
  - Search with `opensearch`, then fetch the REST page summary.
  - It returns the first two sentences, read-only, under the `browser` permission.
  - The model picks it through its guide line and an example. A fast rule catches "who is/who was X" and
    "tell me about X".
  - Disambiguation pages and misses get an honest "I couldn't find that".
- **Speakable text.** Before speaking, `spoken_summary` strips markdown, URLs, bullets and emoji, then takes
  the first two sentences, as it does now. The full text stays in Chat.

## Non-goals

A dedicated wake-word model, echo cancellation, push-to-talk, live partial captions while speaking, and
paid services.

## Anti-goals

- Overheard conversations sent online.
- ARES becoming slower or unusable without internet.
- Wrong facts said confidently.

## Left to the builder

The exact filler and correction regexes, the alias list, the timeout tuning, the test layout (unit tests with
a fake HTTP transport, no real network in tests), and measuring local `beam_size`.

## Verification

- Unit tests for `stt.py` (fake transport, fallback, cooldown), wake aliases, clean-up, `look_up` (fake
  HTTP) and `speakable`.
- `scripts/voice_check.py` run on synthesized speech, both online and with the network forced off.
- One real Groq transcription of a synthesized clip, to confirm the endpoint and key work.
- Real-microphone use remains for the owner to try.
