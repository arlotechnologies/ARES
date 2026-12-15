"""Voice loop: microphone -> speech detection -> speech to text -> wake word -> engine -> spoken reply.

NOT YET TESTED WITH A REAL MICROPHONE. It needs the optional packages:

    pip install faster-whisper sounddevice numpy

Known limits of this first version:
- The wake word is checked on the transcript ("ARES ..."), so the speech model runs
  whenever someone speaks. A dedicated wake-word model (openWakeWord) should gate it.
- There is no echo cancellation. While ARES speaks, the microphone threshold is raised,
  which is crude; use a headset until echo cancellation is added.
- Spoken replies use the Kokoro neural voice when it is installed (English and Hindi voices,
  no Telugu), otherwise the built-in Windows voice.
"""
from __future__ import annotations

import difflib
import math
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from . import winutil
from .textutil import WAKE_NAMES, clean_speech, has_wake_word, is_no, is_stop, speakable

RATE = 16000
BLOCK = 512                     # 32 ms
SILENCE_END = 1.0               # seconds of quiet that end a sentence (room to pause mid-thought)
MAX_SENTENCE = 30.0
HINTS = "ARES, Chrome, Notepad, YouTube, Spotify, Downloads, Documents, volume, brightness, play"
LOCAL_BEAM = 5                  # beam search: fewer wrong words; measured +0.3 s per sentence on this laptop
ONLINE_HEAD_START = 1.0         # wait this long for Groq before settling for the local transcript
ONLINE_GRACE = 0.4              # once the local transcript is ready, give Groq this much longer
ONLINE_UPGRADE_WAIT = 1.5       # wake word heard locally: how long to wait for Groq's better transcript
_QUIT_WAKE = re.compile(rf"^(?:quit|close|exit|shut down|shutdown)\s+{WAKE_NAMES}(?:\s+app)?[.!?]*$", re.I)
VAD_FRAME = 512                  # Silero VAD frame: 32 ms at 16 kHz
VAD_THRESHOLD = 0.62


class _StreamingSilero:
    """Stateful 16 kHz Silero VAD, reusing the ONNX model bundled with faster-whisper."""

    def __init__(self, np):
        from faster_whisper.vad import get_vad_model
        self.session = get_vad_model().session
        self.np = np
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.context = np.zeros(64, dtype=np.float32)

    def probability(self, frame):
        np = self.np
        if len(frame) != VAD_FRAME:
            positions = np.linspace(0, len(frame) - 1, VAD_FRAME)
            frame = np.interp(positions, np.arange(len(frame)), frame).astype(np.float32)
        samples = np.concatenate((self.context, frame)).reshape(1, -1)
        prob, self.h, self.c = self.session.run(None, {"input": samples, "h": self.h, "c": self.c})
        self.context = frame[-64:].copy()
        return float(np.asarray(prob).reshape(-1)[0])


class _WakeDetector:
    """Spot a short English wake utterance with PocketSphinx's local acoustic model."""
    def __init__(self):
        from pocketsphinx import Decoder
        self.decoder = Decoder(kws_threshold=1e-20)
        self.decoder.add_word("ares-wake", "EH R IY Z", False)
        self.decoder.add_keyphrase("wake", "ares-wake")
        self.decoder.activate_search("wake")

    def matches(self, audio, rate, quiet):
        import numpy as np
        if rate != RATE:
            audio = np.interp(np.arange(0, len(audio), rate / RATE), np.arange(len(audio)), audio)
        pcm = np.clip(audio * 32767, -32768, 32767).astype("<i2")
        self.decoder.start_utt()
        self.decoder.process_raw(pcm.tobytes(), False, False)
        self.decoder.end_utt()
        if not self.decoder.hyp():
            return False
        speech_end = len(audio) / RATE - quiet
        return any(s.start_frame < 28 and s.end_frame - s.start_frame >= 18
                   and abs(s.end_frame / 100 - speech_end) < 0.32 for s in self.decoder.seg())


def missing_packages() -> list[str]:
    missing = []
    for name in ("numpy", "sounddevice", "faster_whisper"):
        try:
            __import__(name)
        except Exception:
            missing.append(name.replace("_", "-"))
    return missing


NEURAL_VOICES = {          # Kokoro voices offered in Settings (female first; the model has more)
    "af_heart": ("Heart", "en-us"), "af_bella": ("Bella", "en-us"), "af_nova": ("Nova", "en-us"),
    "af_sarah": ("Sarah", "en-us"), "bf_emma": ("Emma", "en-gb"), "bf_lily": ("Lily", "en-gb"),
    "hf_alpha": ("Alpha (Hindi)", "hi"), "hf_beta": ("Beta (Hindi)", "hi"),
}
DEFAULT_NEURAL = "af_heart"
_SENTENCE = re.compile(r"(?<=[.!?।])\s+")
FIRST_CLIP = 60          # a first sentence longer than this is cut at a comma, so the voice starts sooner


def speech_parts(text: str, first: bool = True) -> list[str]:
    """Split a reply into the pieces the voice makes one at a time. A long first sentence is cut at its first
    comma: the voice model makes a short clip much faster, and the rest is made while it plays."""
    parts = [p.strip() for p in _SENTENCE.split(text or "") if p.strip()]
    if first and parts and len(parts[0]) > FIRST_CLIP:
        head = parts[0]
        cut = next((m.end() for m in re.finditer(r"[,;:—]\s", head) if 15 <= m.start() <= len(head) - 15), None)
        if cut:
            parts[0:1] = [head[:cut].strip(), head[cut:].strip()]
    return parts


class SpeechStream:
    """Sentences handed to the voice while the answer is still being written. close() ends it."""

    def __init__(self):
        import queue
        self._queue: queue.Queue = queue.Queue()
        self.alive = True           # False once the voice failed; then the caller speaks the text itself
        self.closed = False

    def add(self, sentence: str) -> None:
        if not self.closed and sentence.strip():
            self._queue.put(sentence.strip())

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self._queue.put(None)

    def parts(self):
        return iter(self._queue.get, None)


def voices_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ARES" / "voices"


def neural_ready() -> bool:
    """True when the neural voice package and its two model files are present."""
    folder = voices_dir()
    if not ((folder / "kokoro-v1.0.onnx").exists() and (folder / "voices-v1.0.bin").exists()):
        return False
    try:
        import kokoro_onnx  # noqa: F401
        import sounddevice  # noqa: F401
    except Exception:
        return False
    return True


class Speaker:
    """Speaks replies. Uses the neural voice (Kokoro) when it is installed, otherwise the built-in
    Windows voice. stop() cuts speech off at once (barge-in). on_start(text, seconds) is called
    when each sentence actually starts to sound, so captions can follow the audio."""

    def __init__(self, cfg=None, on_start=None):
        self.cfg = cfg
        self.on_start = on_start or (lambda text, seconds: None)
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._kokoro = None
        self._job = 0                      # increases on every speak() and stop(); older jobs give up
        self._active = False
        self._stream: SpeechStream | None = None

    # ------------------------------------------------------------ which voice
    def _choice(self) -> str:
        return (self.cfg["voice"].get("tts_voice") or "") if self.cfg else ""

    def _neural_voice(self) -> str | None:
        chosen = self._choice()
        if chosen in NEURAL_VOICES:
            return chosen if neural_ready() else None
        if chosen == "" and neural_ready():
            return DEFAULT_NEURAL
        return None

    def preload(self) -> None:
        """Load the neural model ahead of time (it takes a few seconds)."""
        voice = self._neural_voice()
        if voice and self._kokoro is None:
            try:
                # The first sentence a model makes is several times slower, so make one silently now.
                self._load().create("Ready.", voice=voice, lang=NEURAL_VOICES[voice][1])
            except Exception:
                pass

    def _load(self):
        with self._lock:
            if self._kokoro is None:
                import onnxruntime as ort
                from kokoro_onnx import Kokoro
                options = ort.SessionOptions()
                options.intra_op_num_threads = min(8, os.cpu_count() or 4)
                session = ort.InferenceSession(str(voices_dir() / "kokoro-v1.0.onnx"), options,
                                               providers=["CPUExecutionProvider"])
                self._kokoro = Kokoro.from_session(session, str(voices_dir() / "voices-v1.0.bin"))
        return self._kokoro

    # ------------------------------------------------------------ speaking
    def speak(self, text: str) -> None:
        text = (text or "").strip()[:900]
        if not winutil.IS_WIN or not text:
            return
        self.stop()
        self._job += 1
        self._active = True
        voice = self._neural_voice()
        if voice:
            target, what = self._speak_neural, speech_parts(text)
        else:
            target, what = self._speak_windows, text
        threading.Thread(target=target, args=(what, voice, self._job), daemon=True, name="ares-speak").start()

    def stream(self) -> SpeechStream | None:
        """Start speaking an answer that is still arriving: add() each finished sentence, then close().
        Only the neural voice can do this; returns None when it is not in use."""
        voice = self._neural_voice() if winutil.IS_WIN else None
        if not voice:
            return None
        self.stop()
        self._job += 1
        self._active = True
        stream = self._stream = SpeechStream()
        threading.Thread(target=self._speak_neural, args=(stream, voice, self._job), daemon=True,
                         name="ares-speak-stream").start()
        return stream

    def _speak_neural(self, parts, voice: str, job: int) -> None:
        """parts: a list of pieces, or a SpeechStream that is still being filled."""
        stream = parts if isinstance(parts, SpeechStream) else None
        made: list[str] = []
        try:
            import queue

            import sounddevice as sd
            kokoro = self._load()
            language = NEURAL_VOICES.get(voice, ("", "en-us"))[1]
            source = stream.parts() if stream else parts
            ready: queue.Queue = queue.Queue(maxsize=2)

            def produce() -> None:             # make the next sentence while the current one plays
                for part in source:
                    if job != self._job:
                        break
                    made.append(part)
                    try:
                        samples, rate = kokoro.create(part, voice=voice, speed=1.0, lang=language)
                    except Exception:
                        continue
                    ready.put((part, samples, rate))
                ready.put(None)

            threading.Thread(target=produce, daemon=True, name="ares-speak-make").start()
            while job == self._job:
                item = ready.get()
                if item is None:
                    break
                part, samples, rate = item
                if job != self._job:
                    break
                self.on_start(part, len(samples) / rate)
                sd.play(samples, rate)
                end = time.time() + len(samples) / rate
                while time.time() < end and job == self._job:
                    time.sleep(0.03)
                if job != self._job:
                    sd.stop()
        except Exception:
            if stream:
                stream.alive = False           # the caller speaks the whole answer another way
            elif job == self._job:             # the neural voice failed: say it with the Windows voice
                self._speak_windows(" ".join(parts), None, job)
                return
        finally:
            if job == self._job:
                self._active = False

    def _speak_windows(self, text: str, _voice, job: int) -> None:
        chosen = self._choice()
        env = dict(os.environ, ARES_TTS=text, ARES_VOICE="" if chosen in NEURAL_VOICES else chosen)
        # A female voice by default; a Windows voice picked in Settings wins.
        script = ("Add-Type -AssemblyName System.Speech;"
                  "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                  "try { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female) } catch {};"
                  "if ($env:ARES_VOICE) { try { $s.SelectVoice($env:ARES_VOICE) } catch {} };"
                  "$s.Speak($env:ARES_TTS)")
        try:
            with self._lock:
                if job != self._job:
                    return
                process = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                           env=env, creationflags=0x08000000)
                self._process = process
            self.on_start(text, None)
            process.wait()
        finally:
            if job == self._job:
                self._active = False

    def speaking(self) -> bool:
        return self._active

    def stop(self) -> None:
        self._job += 1
        self._active = False
        if self._stream is not None:
            self._stream.close()               # wakes the sentence maker so its thread ends
            self._stream = None
        with self._lock:
            if self._process and self._process.poll() is None:
                self._process.kill()
            self._process = None
        if self._kokoro is not None:
            try:
                import sounddevice as sd
                sd.stop()
            except Exception:
                pass


def spoken_summary(text: str) -> str:
    """Long answers are spoken as their first two sentences, without markdown or links; the full text stays in Chat."""
    parts = re.split(r"(?<=[.!?])\s+", speakable(text).strip())
    return " ".join(parts[:2]) if len(parts) > 2 else text


SPOKEN_SENTENCES = 2     # like spoken_summary: long answers are spoken as their first two sentences


def _same(a: str, b: str) -> bool:
    return re.sub(r"\W+", "", a.lower()) == re.sub(r"\W+", "", b.lower())


class ReplyFeed:
    """Speaks a model's answer sentence by sentence while the rest is still being written."""

    def __init__(self, loop):
        self.loop = loop
        self.stream: SpeechStream | None = None
        self.sent: list[str] = []
        self.started = threading.Event()        # set when the first sentence went to the voice

    @staticmethod
    def _sentences(text: str) -> list[str]:
        return [p.strip() for p in _SENTENCE.split(speakable(text)) if p.strip()]

    def update(self, text_so_far: str) -> None:
        self._push(self._sentences(text_so_far)[:-1])     # the last piece may still be growing

    def _push(self, sentences: list[str]) -> None:
        for sentence in sentences[len(self.sent):SPOKEN_SENTENCES]:
            if self.stream is None:
                self.stream = self.loop.speaker.stream()
                if self.stream is None:                     # the Windows voice can't stream
                    return
                self.started.set()
            for piece in speech_parts(sentence, first=not self.sent):
                self.stream.add(piece)
            self.sent.append(sentence)
            self.loop._said = (time.time() + 2, " ".join(self.sent).lower())

    def finish(self, final_text: str) -> bool:
        """Speak what is left of the finished answer. False when nothing was streamed (speak it normally)."""
        if self.stream is None:
            return False
        sentences = self._sentences(final_text)
        if all(_same(a, b) for a, b in zip(self.sent, sentences)):
            self._push(sentences)
        self.stream.close()
        return self.stream.alive


class VoiceLoop:
    def __init__(self, engine, bus=None):
        self.engine = engine
        self.bus = bus
        self.speaker = Speaker(engine.cfg, on_start=self._started)
        self._thread: threading.Thread | None = None
        self._running = False
        self._model = None
        self._load_lock = threading.Lock()
        self._awake_until = 0.0
        self._worker: threading.Thread | None = None
        self._said: tuple[float, str] = (0.0, "")     # echo expiry and the last reply text
        from .voiceguard import Guard
        self.guard = Guard(engine.cfg)                  # noise filtering and the optional owner-only check
        from .stt import OnlineSTT
        self.online = OnlineSTT(engine.cfg)             # Groq Whisper for clips addressed to ARES
        self.last_stt = ""                              # "online" or "local": which one produced the last text
        self.reason = ""
        self.on_voice_wake = None
        self.check_until = 0.0
        self.input_name = ""

    # ------------------------------------------------------------ lifecycle
    def status(self) -> dict:
        missing = missing_packages()
        reason = self.reason
        if missing:
            reason = ("The voice parts of ARES are missing, so it can only type. "
                      "Reinstall ARES with the installer to add them.")
        elif not self.engine.cfg.allowed("microphone"):
            reason = "The microphone permission is off."
        return {"available": not missing, "running": self._running, "reason": reason}

    def sync(self) -> None:
        """Start or stop to match the microphone permission."""
        if self.engine.cfg.allowed("microphone") and not missing_packages():
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="ares-voice")
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self.check_until = self._awake_until = 0
        self.speaker.stop()

    def check_microphone(self):
        """Reserve the next utterance for a local transcription preview."""
        if self.guard.enrolling or self.engine.active():
            raise ValueError("Finish the current task or voice enrollment first.")
        self.speaker.stop()
        self._awake_until = 0
        self.check_until = time.monotonic() + 15
        return {"status": "Say a short sentence.", "device": self.input_name}

    def wake(self) -> None:
        """Open a listening window without the wake word (the user tapped the orb)."""
        self.speaker.stop()
        self._awake_until = time.time() + float(self.engine.cfg["voice"]["follow_up_seconds"])
        self._emit({"type": "state", "state": "listening"})

    def _is_echo(self, text: str) -> bool:
        """True when the microphone just picked up ARES's own voice from the speakers."""
        echo_until, said = self._said
        if not said or time.time() > echo_until:
            return False
        heard = text.lower().strip(" .!?")
        if len(heard) < 4:
            return False
        return heard in said or difflib.SequenceMatcher(None, heard, said[:len(heard) + 20]).ratio() > 0.7

    def _speak(self, text: str) -> None:
        self._said = (time.time() + 2, text.lower())       # extended through playback in _started()
        self.speaker.speak(text)

    def _started(self, text: str, seconds: float | None) -> None:
        """A sentence has just started to sound: tell the orb so its caption follows the audio."""
        # Windows SAPI does not report a duration. Estimate it so its longer replies
        # are still protected from echo while they play.
        duration = seconds if seconds is not None else max(1.0, len(text.split()) / 2.5)
        if self._awake_until:
            self._awake_until = max(self._awake_until, time.time() + duration + float(self.engine.cfg["voice"]["follow_up_seconds"]))
        self._said = (time.time() + duration + 2, self._said[1] or text.lower())
        self._emit({"type": "spoken", "text": text, "seconds": seconds})

    def _emit(self, event: dict) -> None:
        if self.bus:
            self.bus.publish(event)

    # ------------------------------------------------------------ speech to text
    def _transcribe(self, audio, command_context: bool = True, online: bool = False) -> tuple[str, float]:
        """Speech to text. online=True tries Groq first (only for speech addressed to ARES); any problem there
        falls back to the model on this laptop. Fillers and self-corrections are cleaned from the result."""
        if not (online and self.online.ready()):
            self.last_stt = "local"
            text, confidence = self._local(audio, command_context)
            return clean_speech(text), confidence
        # Race Groq against the local model, so a slow network never makes ARES slower than it was.
        pending = self.online.start(audio, HINTS if command_context else None)
        local: dict = {}

        def run_local() -> None:
            try:
                local["result"] = self._local(audio, command_context)
            except Exception:
                local["result"] = ("", 0.0)
        worker = threading.Thread(target=run_local, daemon=True, name="ares-stt-local")
        worker.start()
        result = pending.result(ONLINE_HEAD_START, count_miss=False)
        if result is None:
            worker.join()
            if not pending.done():
                result = pending.result(ONLINE_GRACE)
        if result is not None:
            self.last_stt = "online"
            return clean_speech(result[0]), result[1]
        worker.join()
        self.last_stt = "local"
        text, confidence = local.get("result", ("", 0.0))
        return clean_speech(text), confidence

    def _local(self, audio, command_context: bool = True) -> tuple[str, float]:
        language = self.engine.cfg["voice"].get("language") or "auto"
        with self._load_lock:
            if self._model is None:
                from faster_whisper import WhisperModel
                name = self.engine.cfg["voice"]["stt_model"]
                if language == "en" and name in ("tiny", "base", "small", "medium"):
                    name += ".en"                       # the English-only model: faster and more accurate for English
                options = dict(device="cpu", compute_type="int8", cpu_threads=min(6, os.cpu_count() or 4))
                try:
                    self._model = WhisperModel(name, local_files_only=True, **options)
                except FileNotFoundError:
                    self._model = WhisperModel(name, **options)
        # "auto" detects the language of every sentence, which roughly doubles the time on this CPU.
        # Keep Whisper's calibrated no-speech/log-prob defaults; the live Silero gate
        # screens ambient sound before it reaches this more permissive utterance decoder.
        segments, _info = self._model.transcribe(audio, beam_size=LOCAL_BEAM, temperature=0.0,
                                                 initial_prompt=HINTS if command_context else None, vad_filter=True,
                                                 condition_on_previous_text=False,
                                                 language=None if language == "auto" or self._model_is_english() else language)
        parts, scores = [], []
        for segment in segments:
            if segment.compression_ratio > 2.4 or (segment.no_speech_prob > 0.6 and segment.avg_logprob < -1.0):
                continue
            if segment.text.strip():
                parts.append(segment.text.strip())
                scores.append(segment.avg_logprob)
        text = " ".join(parts).strip()
        # Average token probability: about 0.65-0.8 for clear sentences, lower for single words.
        confidence = math.exp(sum(scores) / len(scores)) if scores else 0.0
        return text, confidence

    def preload(self) -> None:
        """Load the speech model and its voice detector at start, so the first sentence is as quick as the rest."""
        try:
            import numpy as np
            from .voiceguard import ready
            if not missing_packages():
                self._local(np.zeros(RATE, dtype=np.float32))
                from .stt import to_opus
                to_opus(np.zeros(RATE, dtype=np.float32))      # load PyAV on this thread, not mid-request
                if ready() and self.guard.settings["noise_filter"]:
                    self.guard.clean(np.zeros(RATE, dtype=np.float32))
        except Exception:
            pass

    def _model_is_english(self) -> bool:
        return bool(self._model) and getattr(self._model, "model_size_or_path", "").endswith(".en")             if hasattr(self._model, "model_size_or_path") else self.engine.cfg["voice"].get("language") == "en"

    # ------------------------------------------------------------ main loop
    def _run(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
        except Exception as error:
            self.reason, self._running = f"Voice packages missing: {error}", False
            return
        noise = 0.002
        vad = None
        try:
            spotter = _WakeDetector()
        except (ImportError, RuntimeError):
            spotter = None
        vad_history: list[bool] = []
        speech: list = []
        pre_roll: list = []
        quiet = 0.0
        started = 0.0
        stream = None
        try:
            input_rate = RATE
            frames = BLOCK
            try:
                stream = sd.InputStream(samplerate=input_rate, channels=1, blocksize=frames, dtype="float32")
                stream.start()
            except Exception:
                # Many Windows microphones expose only 44.1 or 48 kHz. Capture at
                # the device's native rate and resample complete utterances for Whisper.
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
                device = sd.query_devices(kind="input")
                input_rate = int(round(device.get("default_samplerate") or 48000))
                frames = max(1, round(BLOCK * input_rate / RATE))
                stream = sd.InputStream(samplerate=input_rate, channels=1, blocksize=frames, dtype="float32")
                stream.start()
        except Exception as error:
            self.reason, self._running = f"No microphone: {error}", False
            return
        self.reason = ""
        self.input_name = sd.query_devices(stream.device)["name"]
        try:
            vad = _StreamingSilero(np)
        except Exception as error:
            self.reason = f"Speech detector unavailable: {error}"
            self._running = False
            stream.stop()
            stream.close()
            return
        try:
            while self._running and self.engine.cfg.allowed("microphone"):
                block, _overflow = stream.read(frames)
                if self.check_until and time.monotonic() > self.check_until and not speech:
                    self.check_until = 0
                    self._emit({"type": "mic_check", "status": "No speech detected. Check the Windows input device and try again."})
                samples = block[:, 0]
                level = float(np.sqrt(np.mean(samples * samples)))
                voice_prob = vad.probability(samples * min(6.0, 0.035 / max(0.001, level)))
                vad_history = (vad_history + [voice_prob >= VAD_THRESHOLD])[-5:]
                voice_active = sum(vad_history) >= 3
                threshold = max(0.001, min(0.012, noise * 1.35)) * (3.0 if self.speaker.speaking() else 1.0)
                loud = level > threshold and voice_active
                if not speech:
                    if not loud:
                        noise = 0.98 * noise + 0.02 * level     # track ambient sound even when it is loud
                        pre_roll = (pre_roll + [samples.copy()])[-5:]  # retain 160 ms before speech starts
                        continue
                    
                    speech, quiet, started = [*pre_roll, samples.copy()], 0.0, time.time()
                    self.online.warm()          # open the Groq connection now (sends no audio) so it is ready
                    pre_roll.clear()
                    if time.time() < self._awake_until or self.engine.pending is not None:
                        self._emit({"type": "state", "state": "listening"})
                    continue
                speech.append(samples.copy())
                quiet = 0.0 if loud else quiet + len(samples) / input_rate
                if (spotter and 0.28 <= quiet < 0.28 + len(samples) / input_rate
                        and len(speech) * len(samples) / input_rate < 1.7
                        and time.time() >= self._awake_until and not self.engine.active()
                        and not self.check_until and not self.guard.enrolling and not self.guard.settings["owner_only"]
                        and not self.speaker.speaking() and time.time() > self._said[0]
                        and spotter.matches(np.concatenate(speech), input_rate, quiet)):
                    speech.clear()
                    vad_history.clear()
                    self._listen_for_follow_up()
                    self._chime()
                    self._emit({"type": "state", "state": "listening"})
                    if self.on_voice_wake:
                        self.on_voice_wake()
                    continue
                if quiet < SILENCE_END and time.time() - started < MAX_SENTENCE:
                    continue
                audio = np.concatenate(speech)
                speech = []
                if len(audio) < input_rate * 0.3:
                    continue
                if input_rate != RATE:
                    target_length = max(1, round(len(audio) * RATE / input_rate))
                    positions = np.linspace(0, len(audio) - 1, target_length)
                    audio = np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)
                self._heard(audio)
        finally:
            stream.stop()
            stream.close()
            self._running = False
            self._emit({"type": "state", "state": "idle"})        # the orb must never stay on "listening"

    def _chime(self) -> None:
        """A soft two-note tone: ARES heard its name and is listening."""
        try:
            import numpy as np
            import sounddevice as sd
            t = np.arange(int(RATE * 0.09)) / RATE
            note = lambda f: (np.sin(2 * np.pi * f * t) * np.hanning(len(t)) * 0.12).astype(np.float32)  # noqa: E731
            sd.play(np.concatenate([note(784), note(1046)]), RATE)
        except Exception:
            pass

    def _listen_for_follow_up(self) -> None:
        self._awake_until = time.time() + float(self.engine.cfg["voice"]["follow_up_seconds"])

    def _heard(self, audio) -> None:
        if self.guard.enrolling:                        # teaching ARES the owner's voice: learn, do not act
            left = self.guard.add_sample(self.guard.clean(audio))
            self._emit({"type": "enrol", "left": left})
            if left == 0:
                self._speak("Thank you. I know your voice now.")
            return
        audio = self.guard.clean(audio)
        checking = bool(self.check_until)
        awake = time.time() < self._awake_until
        import numpy as np
        peak = float(np.max(np.abs(audio), initial=0.0))
        if 0 < peak < 0.25:
            audio = audio * min(8.0, 0.25 / peak)
        # Speech already meant for ARES (awake, a yes/no waiting, a microphone check) goes straight to the
        # accurate online model. Anything else is first checked on this laptop for the wake word, so room
        # conversation never leaves the computer.
        direct = awake or checking or self.engine.pending is not None
        text, confidence = self._transcribe(audio, online=direct)
        if checking:
            self.check_until = 0
            self._emit({"type": "mic_check", "status": f"Heard: {text}" if text else "Sound detected, but no clear words."})
            return
        if not text:
            self._emit({"type": "state", "state": "idle"})
            return
        if self._is_echo(text):
            self._emit({"type": "state", "state": "idle"})
            return
        owner, score = self.guard.is_owner(audio)
        if not owner:                                           # owner-only voice is on and this is someone else
            self._emit({"type": "voice_rejected", "score": round(score, 2)})
            self._emit({"type": "state", "state": "idle"})
            return
        if is_stop(text):
            self.speaker.stop()
            # A bare "stop" needs no wake word while something is running or waiting.
            if awake or has_wake_word(text) or self.engine.active():
                self.engine.stop()
            self._awake_until = 0.0
            self._emit({"type": "state", "state": "idle"})
            return
        quit_wake = bool(_QUIT_WAKE.fullmatch(text.strip()))
        if not (awake or has_wake_word(text) or quit_wake or (self.engine.pending and is_no(text))):
            self._emit({"type": "state", "state": "idle"})
            return                                              # not addressed to ARES: drop it
        from .textutil import normalize
        if not awake and confidence < 0.53:
            self._emit({"type": "state", "state": "idle"})
            return
        if not direct and self.last_stt == "local" and self.online.ready():
            better = self.online.start(audio, HINTS).result(ONLINE_UPGRADE_WAIT)   # addressed: the accurate words
            if better is not None and better[0].strip():
                text, confidence = clean_speech(better[0]), max(confidence, better[1])
                self.last_stt = "online"
        if not awake and has_wake_word(text) and self.on_voice_wake:
            self.on_voice_wake()
        if has_wake_word(text) and not normalize(text):         # just "ARES": wait for the command, don't answer
            self._listen_for_follow_up()
            self._chime()
            self._emit({"type": "state", "state": "listening"})
            return
        if self._worker and self._worker.is_alive():
            return                                              # still working; only "stop" gets through
        self._emit({"type": "heard", "text": text})
        # Act on another thread so the microphone keeps listening for "stop" during long tasks.
        self._worker = threading.Thread(target=self._act, args=(text, confidence), daemon=True,
                                        name="ares-voice-act")
        self._worker.start()

    def _act(self, text: str, confidence: float) -> None:
        # If the answer is not ready in 2 seconds, say so, so the user knows ARES is working.
        done = threading.Event()
        feed = ReplyFeed(self)                  # a model's answer starts to sound at its first sentence
        def reassure() -> None:
            if not done.wait(2.0) and not feed.started.is_set() and self.engine.active():
                self._speak("One moment, please.")
        threading.Thread(target=reassure, daemon=True, name="ares-reassure").start()
        brain = self.engine.brain
        if brain is not None:
            brain.on_partial = feed.update
        try:
            response = self.engine.handle(text, confidence)
        finally:
            if brain is not None:
                brain.on_partial = None
            done.set()
        self._listen_for_follow_up()
        if not response.text:
            return
        if response.kind == "chat" and feed.finish(response.text):
            return
        self._speak(spoken_summary(response.text))

    def say(self, text: str) -> None:
        self._speak(text)
