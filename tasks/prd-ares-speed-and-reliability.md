# PRD: ARES speed and reliability

Date: 16 November 2026 | Applies to: ARES 0.1.1 | Follows: `tasks/prd-ares-v0-1.md`

## Answers this PRD is built on

| # | Question | Answer |
|---|---|---|
| 1 | Speed | First speed up the existing pipeline and model (C), then add fast rules for common commands and a smaller local model (A). Online APIs are never the default. |
| 1b | Engines | One system that sends each request to every configured engine that is ready (local, and online only if the user added a key) at the same time, and uses the first valid answer. |
| 2 | Quit | Quit stops everything: ARES, the microphone, the avatars, the model in memory, and the Ollama engine itself (B). |
| 3 | Avatars | A connector's avatar appears only while its own task runs; the ARES orb rests in a corner while ARES is on (B). |
| 4 | Listening | Continuous listening: ARES keeps listening, and when the user stops talking, that sentence is one command, which is executed and answered. |
| 5 | "Play a song on YouTube" | Open the first matching video directly so it starts playing (A). |

## Decisions from the second round of questions (16 November 2026)

| Area | Decision |
|---|---|
| Wake word | Say "ARES" to start; 8 seconds of follow-ups without it |
| Speech language | English by default (fixed, not detected) |
| 404 source | Opening a website; test and fix every link ARES can open |
| Local model | Keep `qwen3:4b`, always loaded while ARES is on (about 3 GB RAM) |
| "Play X" with no app named | Spotify; if Spotify is missing or signed out, Spotify in the browser |
| Tone | Polite and formal ("The volume has been set to 30.") |
| End of sentence | 0.7 seconds of silence |
| Interrupting ARES | Your voice stops ARES mid-reply and it listens (best with a headset) |
| Listening cue | A soft chime when it hears "ARES" |
| Confirming | Voice "yes" or the Yes button |
| Slow thinking | After 2 seconds, says "One moment, please." |
| Long answers | Speak a one- or two-sentence summary; full text in Chat |
| Reply language | Same as the user's; Telugu written in chat and spoken in English (no Telugu voice yet) |
| Browser | The Windows default browser |
| Web search | Google |
| Missing app | Offer to install it with winget, on a spoken or clicked yes |
| Closing the window | Quits completely (server, microphone, avatars, model, and Ollama if ARES started it) |
| Start at sign-in | On (ARES starts in the background with the resting orb) |
| Avatar bubble | Shows what it is doing |
| Reminders | Spoken aloud and shown as a Windows notification |
| Confirmation scope | Unchanged: changes ask once; deleting, sending, shutting down need an explicit yes |
| History | Kept until the user deletes it |
| Updates | Check the ARES releases page daily and ask before downloading (needs a public releases page; none exists yet) |
| Errors | Local log only |

These replace any conflicting text above: "Play a song on YouTube" (US-009) applies when YouTube is named; plain "play X" uses Spotify. Closing the window now quits ARES (US-013).

## 1. Introduction

Real use of ARES 0.1.1 showed it is too slow and not reliable enough to use day to day:

- Answers through the local model take about 6 seconds or more; online answers also felt slow.
- Some actions open a page that says 404 (not found).
- "Open YouTube and play a song" opened a web search instead of playing the song. A follow-up such as "in YouTube, search …" searched the whole sentence on the web again instead of continuing on YouTube.
- ARES often says "I didn't hear that" even when the user spoke.
- The orb keeps showing "listening" after the user stops it.
- After quitting, parts of ARES (the model engine, the avatars) keep running in the background.
- Replies sound robotic rather than natural and human.

This PRD fixes these so ARES is fast, predictable and pleasant to talk to.

## 2. Goals

- A common command (open, play, search, volume, brightness, time) is understood in under 300 ms after the sentence ends, with no model involved.
- A request that needs the model starts speaking its answer within 2.5 seconds on the target laptop (i5-1335U, 16 GB, no graphics card) with the smaller local model.
- No action opens a page that does not exist (zero 404s in the test set).
- "Play X on YouTube" starts the video playing in at most 4 seconds on a normal connection.
- Each spoken sentence is one command: ARES acts when the user stops talking, and never answers "I didn't hear that" when the transcript has words in it.
- Quit leaves no ARES, avatar or Ollama process running.
- Replies are short, warm and natural to hear.

## 3. User stories

"Tests pass" means `python -X utf8 -m unittest discover -s tests -t .` exits with no failures.

### Phase C: speed up what exists

#### US-001: Measure before changing
**Description:** As a developer, I want each stage of a request timed, so that every later change is judged by numbers.

**Acceptance Criteria:**
- [ ] Each request records the time spent in: end of speech, noise filter, transcription, rules, model, action, first spoken audio
- [ ] The times are written to the log and shown in a new "Speed" line in the Activity tab
- [ ] `scripts/speed_check.py` runs 20 fixed sentences (typed, not spoken) and prints the median and slowest time per stage
- [ ] Tests pass

#### US-002: Keep the model warm and short
**Description:** As a user, I want the model ready the moment I speak, so that the first answer is not slow.

**Acceptance Criteria:**
- [ ] The model is loaded and its fixed prompt is cached when ARES starts, and kept loaded while ARES is running (not unloaded after 20 minutes)
- [ ] The fixed prompt sent to the model lists only the tools that are switched on (connectors that are off are left out)
- [ ] The model's reply is limited to what the JSON answer needs (no more than 120 tokens for commands)
- [ ] A second identical request is at least 40% faster than the first, measured by `speed_check.py`
- [ ] Tests pass

#### US-003: Faster speech recognition
**Description:** As a user, I want ARES to understand me quickly after I stop talking.

**Acceptance Criteria:**
- [ ] The speech model language is fixed to the language chosen in Voice settings (English by default) instead of detecting it on every sentence
- [ ] Transcription of a 3-second sentence takes under 1 second on the target laptop
- [ ] Users who speak Hindi or Telugu can choose "Detect my language" in Voice settings, which is slower and says so
- [ ] Tests pass

#### US-004: Answers start speaking sooner
**Description:** As a user, I want to hear ARES start answering quickly, even if the answer is long.

**Acceptance Criteria:**
- [ ] Speech starts as soon as the first sentence of the reply is ready (already true for the natural voice); the Windows voice starts within 300 ms
- [ ] The natural voice is loaded when ARES starts, not on first use
- [ ] Tests pass

### Phase A: fast rules and a smaller model

#### US-005: Common commands never wait for the model
**Description:** As a user, I want everyday commands to happen instantly.

**Acceptance Criteria:**
- [ ] Rules handle these without the model: open an app or website, play something on YouTube, search YouTube, search the web, volume, mute, brightness, theme, time, date, weather in a city, media play/pause/next/previous, switch to an app, lock the screen
- [ ] Each of the above is covered by at least 3 English phrasings and 1 Hindi or Telugu phrasing in the tests
- [ ] Rule matching takes under 5 ms per sentence (median)
- [ ] Tests pass

#### US-006: The right size of local model
**Description:** As a user on a laptop without a graphics card, I want a model that answers in about 2 seconds.

**Acceptance Criteria:**
- [ ] On a laptop without a separate graphics card, setup recommends the 1.7B model; the 4B model stays available as "More capable, slower"
- [ ] `scripts/model_check.py` reports both models' accuracy and speed side by side
- [ ] The 1.7B model's median time per request is under 2.5 s on the target laptop
- [ ] Tests pass

#### US-007: Several engines at once, first answer wins
**Description:** As a user with more than one engine set up, I want ARES to use whichever answers first.

**Acceptance Criteria:**
- [ ] When more than one engine is ready (for example the local model and an online provider with a saved key), the request is sent to all of them at the same time
- [ ] The first answer that is valid JSON and names a real tool (or a reply) is used; the others are cancelled or ignored
- [ ] Online providers are only used if the user saved a key and switched "Use online services too" on; the default is local only
- [ ] The answer shows which engine answered (in the Activity tab)
- [ ] If every engine fails, ARES says so in one sentence (for example "I can't think right now: the model is not running")
- [ ] Tests pass with two fake engines of different speeds

### Defects

#### US-008: No 404 pages
**Description:** As a user, I want every link ARES opens to work.

**Acceptance Criteria:**
- [ ] Find and fix every place that can open a missing page; known suspects: the Discord "open" action (opens a fixed address), Google Translate and Notion search links, `open_url` with a bare word that is not a site
- [ ] `open_url` only opens addresses with a known domain ending; anything else becomes a web search
- [ ] A test opens (without a browser) every address each connector can build for sample inputs and checks each returns a status below 400; this test can be skipped offline
- [ ] Tests pass

#### US-009: Play a song on YouTube
**Description:** As a user, I want "open YouTube and play Believer" to start that song playing.

**Acceptance Criteria:**
- [ ] "play X on YouTube", "open YouTube and play X", "YouTube pe X chalao", "YouTube lo X play cheyyi" all route to `youtube_play` with the song name only (not the whole sentence)
- [ ] `youtube_play` finds the first matching video and opens its watch page so it starts playing, without an API key (by reading the search results page)
- [ ] If no video is found, it opens the search results instead and says so
- [ ] Tests pass with a saved copy of a search results page (no network)

#### US-010: Follow-up commands continue the same thing
**Description:** As a user, after "open YouTube", I want "search lo-fi music" to search YouTube, not the web.

**Acceptance Criteria:**
- [ ] ARES remembers the last app or site it opened for 2 minutes
- [ ] "search X" right after opening YouTube searches YouTube; after Maps, searches Maps; otherwise the web
- [ ] "in YouTube, search X" and "on YouTube search X" search YouTube for X only
- [ ] Tests pass

#### US-011: Continuous listening that ends on silence
**Description:** As a user, I want to just talk: when I stop, ARES acts.

**Acceptance Criteria:**
- [ ] The microphone loop keeps running; a sentence ends after 0.7 s of silence and is then transcribed and acted on as one command
- [ ] "I didn't hear that" is only said when the transcript is empty; any transcript with words is acted on or answered
- [ ] Short noises under 0.3 s and anything the voice detector marks as non-speech are ignored silently
- [ ] The wake word is still required to start a conversation, and for 8 seconds after each answer no wake word is needed (follow-ups); this can be switched to "Always listening, no wake word" in Voice settings
- [ ] Tests pass with recorded speech and silence

#### US-012: Stop really stops
**Description:** As a user, when I say or press stop, I want ARES to stop listening and talking at once.

**Acceptance Criteria:**
- [ ] "stop" (spoken) and the Stop button stop speech, cancel the running action, and return the orb to "Ready" within 300 ms
- [ ] The orb never shows "Listening" unless the microphone loop is actually recording a sentence
- [ ] Turning the microphone off stops the loop within 1 second and the orb says "Microphone off"
- [ ] Tests pass

#### US-013: Quit means quit
**Description:** As a user, when I quit ARES, I want nothing of it left running.

**Acceptance Criteria:**
- [ ] Quit (button, tray, or closing the last window when "Start at sign-in" is off) stops the server, the microphone loop, the avatars, unloads the model, and stops the Ollama engine if ARES started it
- [ ] Ollama is not stopped if it was already running before ARES started (another app may be using it)
- [ ] After quitting, no `pythonw.exe` running ARES and no ARES avatar window remain (checked in a test that starts and quits ARES)
- [ ] Tests pass

#### US-014: Avatars only when they work
**Description:** As a user, I want connector avatars to appear only while they are doing something.

**Acceptance Criteria:**
- [ ] A connector's avatar appears when its action starts and leaves when it finishes
- [ ] The ARES orb rests small in the bottom-right corner while ARES is on, and disappears when ARES quits or the avatar setting is off
- [ ] Avatars never take the keyboard focus or block clicks
- [ ] Tests pass

#### US-015: A natural, human tone
**Description:** As a user, I want ARES to sound like a friendly person, not a machine.

**Acceptance Criteria:**
- [ ] Every fixed reply in the code is rewritten in short, warm, natural English (for example "Done, the volume's at 30." instead of "Volume is now 30.")
- [ ] The model's instructions ask for one or two short, natural sentences, matching the user's language
- [ ] Confirmations are phrased as a question a person would ask ("Want me to move these 14 files to the Recycle Bin?")
- [ ] Tests updated to the new wording pass

## 4. Functional requirements

- FR-1: The system must time every stage of every request and keep the timings in the log.
- FR-2: The system must answer the common commands in US-005 with rules, without calling any model.
- FR-3: The system must keep the selected local model loaded while ARES is running.
- FR-4: The system must send the model only the tools that are switched on.
- FR-5: When several engines are ready, the system must query them in parallel and use the first valid answer.
- FR-6: Online engines must never be used unless the user saved a key and switched online use on.
- FR-7: The system must never open an address that is not a known site; other text becomes a search.
- FR-8: "Play X on YouTube" must open the first matching video's watch page.
- FR-9: The system must remember the last opened app or site for 2 minutes and use it for follow-up searches.
- FR-10: Each spoken sentence, ended by 0.7 s of silence, must be treated as one command.
- FR-11: "I didn't hear that" must only be used for an empty transcript.
- FR-12: Stop must end speech, the action in progress and the listening state within 300 ms.
- FR-13: Quit must stop every ARES process, the avatars, the loaded model, and the Ollama engine if ARES started it.
- FR-14: Connector avatars must only be on screen during their own actions; the ARES orb rests in a corner while ARES is on.
- FR-15: All replies must be short, natural and friendly, in the user's language.

## 5. Non-goals

- No online engine as the default.
- No new connectors or new features in this PRD.
- No change to the safety rules (confirmations, permissions, Recycle Bin).
- No GPU-specific speed work (the target laptop has none).

## 6. Design considerations

- The Activity tab gains a "Speed" column: total time and which engine answered.
- Voice settings gain: "Language" (English, Hindi, Telugu, Detect my language) and "Always listening, no wake word".
- Intelligence gains: "Use online services too" (off by default), shown only when a key is saved.
- The resting ARES orb is small (about 48 px) and semi-transparent, bottom-right above the taskbar.

## 7. Technical considerations

- Where time goes today (measured earlier): model about 6 s per request with `qwen3:4b` on battery; transcription about 2 s with language detection, about 1 s without; natural voice generation about real time.
- Parallel engines: use one thread per engine and a shared "first answer" event; Ollama only serves one request at a time, so two local engines on the same Ollama server give no benefit.
- YouTube without an API key: the search results page embeds the video IDs (`"videoId":"..."`); take the first one. This can break if YouTube changes its page; fall back to the results page and record the failure.
- Stopping Ollama: only stop the process ARES started (keep its process handle); never kill an Ollama that was already running.
- The 404 sources must be found by testing every link each connector builds, not by guessing.

## 8. Success metrics

- Median time from end of speech to the start of the spoken answer: under 1.5 s for common commands, under 3 s for model requests (target laptop, local model).
- Zero 404 pages in the link test.
- "I didn't hear that" said for 0 of 50 recorded test sentences that contain speech.
- After Quit: 0 ARES-related processes running.
- In a 20-sentence session, the user does not have to repeat any command because ARES misunderstood a common command.

## 9. Open questions

1. Should the wake word stay required to start a conversation (this PRD keeps it, with an "Always listening" option), or should ARES act on every sentence it hears by default?
2. Which exact action produced the 404 you saw? Knowing it lets US-008 start with the confirmed case.
3. Which language should speech recognition default to: English only, or Hindi or Telugu for you?
