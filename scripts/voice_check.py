"""Check the voice path without a person speaking and without making a sound.

The built-in Windows voice writes test sentences to WAV files; the speech model transcribes
them; the transcript goes through the same code the microphone loop uses. Spoken replies are
captured instead of played. Settings and data go to a temporary folder.

    .venv\\Scripts\\python -X utf8 scripts\\voice_check.py [--mic]

--mic also opens the microphone for one second and reports the sound level (nothing is kept).
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
TMP = Path(tempfile.mkdtemp(prefix="ares-voice-"))
os.environ["ARES_HOME"] = str(TMP / "home")

import numpy as np                      # noqa: E402

from ares import winutil                # noqa: E402
from ares.core import Engine            # noqa: E402
from ares.voice import RATE, VAD_FRAME, VAD_THRESHOLD, VoiceLoop, _StreamingSilero  # noqa: E402

_SYNTH = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($env:ARES_WAV, $f)
$s.Speak($env:ARES_TTS)
$s.Dispose()
"""

# (sentence, what must happen)
CASES = [
    ("ARES", "wake"),
    ("what time is it", "clock"),
    ("Ares, open YouTube and play Believer", "play_youtube"),
    ("ARES, what time is it", "clock"),
    ("Ares, volume to thirty", "set_volume"),
    ("no", "cancelled"),
    ("Ares, open the downloads folder", "open_folder"),
    ("Ares, take a screenshot", "screenshot"),
    ("the weather is nice today", "ignored"),
    ("quit ARES", "quit_ares"),
    ("Ares, add a meeting tomorrow at five p m", "calendar_create"),
    ("stop", "cancelled"),
]


def synth(text: str, index: int):
    path = TMP / f"{index}.wav"
    winutil.ps(_SYNTH, {"ARES_WAV": str(path), "ARES_TTS": text}, timeout=60)
    with wave.open(str(path), "rb") as wav:
        assert wav.getframerate() == RATE and wav.getnchannels() == 1
        data = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


class Quiet:
    """Stands in for the speaker so the check makes no sound."""
    def __init__(self): self.said = []
    def speak(self, text): self.said.append(text)
    def stop(self): pass
    def speaking(self): return False


def main() -> int:
    events = []
    engine = Engine(notify=events.append)
    for name in ("apps", "files", "calendar", "system_settings"):   # microphone stays off: no live capture
        engine.cfg["permissions"][name] = True
    engine.cfg["llm"]["enabled"] = False
    loop = VoiceLoop(engine, bus=None)
    loop.speaker = Quiet()
    loop._chime = lambda: None                 # keep the documented check silent

    start = time.time()
    loop._transcribe(np.zeros(RATE, dtype=np.float32))
    print(f"speech model loaded in {time.time() - start:.1f} s\n")

    noise = np.random.default_rng(7).normal(0.0, 0.03, RATE * 2).astype(np.float32)
    vad = _StreamingSilero(np)
    noise_frames = np.pad(noise, (0, (-len(noise)) % VAD_FRAME)).reshape(-1, VAD_FRAME)
    noise_probs = [vad.probability(frame) for frame in noise_frames]
    noise_text, _ = loop._transcribe(noise, command_context=False)
    noise_ok = max(noise_probs, default=1.0) < VAD_THRESHOLD and not noise_text
    passed = int(noise_ok)
    print(f"{'PASS' if noise_ok else 'FAIL'}  background noise rejected "
          f"(Silero max {max(noise_probs, default=0.0):.2f}; Whisper: {noise_text!r})")

    wake_audio = synth("ARES, what time is it", len(CASES))
    loop._awake_until = 0.0
    before = len(engine.store.recent_log(500))
    loop._heard(wake_audio)                 # no-prompt idle decode, then command-aware decode after ARES
    if loop._worker:
        loop._worker.join(30)
    new = engine.store.recent_log(500)[:len(engine.store.recent_log(500)) - before]
    wake_ok = bool(new and new[0]["tool"] == "clock")
    passed += wake_ok
    print(f"{'PASS' if wake_ok else 'FAIL'}  live wake-to-command Whisper flow")

    for index, (sentence, expect) in enumerate(CASES):
        audio = synth(sentence, index)
        if index == 0 or CASES[index - 1][1] != "wake":
            loop._awake_until = 0.0                # every sentence must earn its own wake word, except a follow-up
        if expect != "cancelled":
            engine.pending = None                  # cases are independent; only no/stop answer a prompt
        before = len(engine.store.recent_log(500))
        said_before = len(loop.speaker.said)
        start = time.time()
        text, confidence = loop._transcribe(audio)
        stt = time.time() - start
        if index > 0 and CASES[index - 1][1] == "wake":
            # Model initialization time is not time between the user's utterances.
            loop._awake_until = time.time() + float(engine.cfg["voice"]["follow_up_seconds"])
        transcribe = loop._transcribe
        loop._transcribe = lambda _audio, command_context=True, online=False, result=(text, confidence): result
        loop._heard(audio)
        loop._transcribe = transcribe
        if loop._worker:
            loop._worker.join(30)
        log = engine.store.recent_log(500)
        new = log[: len(log) - before]
        reply = loop.speaker.said[said_before:] or [""]
        if expect == "wake":
            ok = not new and reply == [""] and loop._awake_until > time.time()
            got = "listening, no answer" if ok else "answered"
        elif expect == "ignored":
            ok = not new and reply == [""]
            got = "ignored" if ok else "acted"
        elif expect == "quit_ares":
            pending = engine.pending.tool.name if engine.pending else None
            prompt_ok = bool(engine.pending and "Are you sure you want to quit ARES?" in engine.pending.decision.prompt)
            confirmation = engine.handle("yes") if prompt_ok else None
            ok = pending == expect and bool(confirmation and confirmation.kind == "done" and confirmation.tool == expect)
            got = "confirmed quit" if ok else str(pending)
        elif expect == "cancelled":
            ok = engine.pending is None and bool(new) and new[0]["outcome"] == "cancelled"
            got = new[0]["outcome"] if new else "nothing"
        else:
            pending = engine.pending.tool.name if engine.pending else None
            tool = pending or (new[0]["tool"] if new else None)
            ok = tool == expect
            got = str(tool)
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  said: {sentence!r}\n      heard: {text!r}  conf {confidence:.2f}  "
              f"{len(audio) / RATE:.1f} s audio in {stt:.2f} s\n      result: {got}   reply: {reply[0][:70]!r}")
    engine.stop()
    print(f"\n{passed} of {len(CASES) + 2} passed")

    if "--mic" in sys.argv:
        import sounddevice as sd
        try:
            device = sd.query_devices(kind="input")
            block = sd.rec(RATE, samplerate=RATE, channels=1, dtype="float32")
            sd.wait()
            level = float(np.sqrt(np.mean(block * block)))
            print(f"microphone: {device['name']}  level over 1 s: {level:.4f} (0.015 is the speech threshold)")
        except Exception as error:
            print(f"microphone: could not open ({error})")
    engine.store.close()
    return 0 if passed == len(CASES) + 2 else 1


if __name__ == "__main__":
    raise SystemExit(main())
