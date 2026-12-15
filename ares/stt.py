"""Online speech to text: Groq's Whisper large-v3-turbo, with the local model as the backup.

Only clips that are addressed to ARES reach this module (the voice loop checks the wake word on the
laptop first), so room conversation never leaves the computer. Any problem — no key, no internet, a slow or
odd answer — returns None, and the voice loop uses the local transcript instead.

Speed on a slow connection (measured 2026-12-05: a fresh HTTPS connection took 4.5 s, a reused one 0.5 s):
- one HTTPS connection is kept open and reused, and warm() opens it as soon as someone starts speaking;
- clips are sent as Opus (about 4 KB per second instead of 32 KB for WAV) when PyAV is installed;
- start() runs the request in the background, so the voice loop can race it against the local model.
After a failure, or several answers in a row that came too late to use, online listening rests for COOLDOWN
seconds so being offline does not add a delay to every sentence.
"""
from __future__ import annotations

import http.client
import io
import json
import math
import threading
import time
import uuid
import wave
from array import array
from concurrent.futures import ThreadPoolExecutor

HOST = "api.groq.com"
PATH = "/openai/v1/audio/transcriptions"
URL = f"https://{HOST}{PATH}"
DEFAULT_MODEL = "whisper-large-v3-turbo"
TIMEOUT = 6.0                   # socket timeout; the voice loop's own deadlines are much shorter
COOLDOWN = 60.0
MISSES_BEFORE_REST = 3
RATE = 16000


def to_wav(audio, rate: int = RATE) -> bytes:
    """Mono 16-bit PCM WAV, in memory."""
    if hasattr(audio, "astype"):                  # numpy array: fast path
        import numpy as np
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    else:
        pcm = array("h", (int(max(-1.0, min(1.0, float(x))) * 32767) for x in audio)).tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


def to_opus(audio, rate: int = RATE, bitrate: int = 32000) -> bytes | None:
    """Ogg/Opus in memory, or None when PyAV (installed with faster-whisper) is not available."""
    try:
        import av
        import numpy as np
    except ImportError:
        return None
    try:
        out = io.BytesIO()
        with av.open(out, "w", format="ogg") as container:
            stream = container.add_stream("libopus", rate=rate)
            stream.bit_rate = bitrate
            stream.layout = "mono"
            pcm = (np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype("<i2").reshape(1, -1)
            frame = av.AudioFrame.from_ndarray(pcm, format="s16", layout="mono")
            frame.sample_rate = rate
            for packet in stream.encode(frame):
                container.mux(packet)
            for packet in stream.encode(None):
                container.mux(packet)
        return out.getvalue()
    except Exception:
        return None


def encode(audio) -> tuple[bytes, str, str]:
    """(bytes, file name, content type): Opus when possible, otherwise WAV."""
    opus = to_opus(audio)
    if opus:
        return opus, "speech.ogg", "audio/ogg"
    return to_wav(audio), "speech.wav", "audio/wav"


def _multipart(fields: dict[str, str], audio: bytes, filename: str = "speech.wav",
               mime: str = "audio/wav") -> tuple[bytes, str]:
    boundary = "ares" + uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
                 f"Content-Type: {mime}\r\n\r\n".encode() + audio + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class HTTPError(Exception):
    def __init__(self, code: int):
        super().__init__(f"Groq answered {code}")
        self.code = code


class _Connection:
    """One reused HTTPS connection to Groq. A stale kept-alive connection is retried once on a fresh one."""

    def __init__(self):
        self._conn: http.client.HTTPSConnection | None = None
        self._used = 0.0
        self._lock = threading.Lock()

    def _open(self, timeout: float) -> http.client.HTTPSConnection:
        if self._conn is None:
            self._conn = http.client.HTTPSConnection(HOST, timeout=timeout)
            self._conn.connect()
        return self._conn

    def _close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        self._conn = None

    def warm(self) -> None:
        """Open the connection ahead of time (DNS and TLS are the slow part). Sends nothing."""
        if not self._lock.acquire(blocking=False):
            return                                 # a request is already using it
        try:
            if self._conn is not None and time.monotonic() - self._used > 50:
                self._close()                      # servers drop idle connections; start a fresh one
            self._open(TIMEOUT)
            self._used = time.monotonic()
        except Exception:
            self._close()
        finally:
            self._lock.release()

    def post(self, url: str, body: bytes, headers: dict, timeout: float) -> dict:
        with self._lock:
            for attempt in (1, 2):
                fresh = self._conn is None
                try:
                    conn = self._open(timeout)
                    conn.timeout = timeout
                    if conn.sock is not None:
                        conn.sock.settimeout(timeout)
                    conn.request("POST", PATH, body=body, headers=headers)
                    reply = conn.getresponse()
                    raw = reply.read()
                    self._used = time.monotonic()
                    if reply.status != 200:
                        raise HTTPError(reply.status)
                    return json.loads(raw.decode("utf-8"))
                except HTTPError:
                    raise
                except (http.client.HTTPException, OSError):
                    self._close()
                    if fresh or attempt == 2:
                        raise
            raise OSError("unreachable")


def _load_key(provider: str) -> str | None:
    from . import providers
    return providers.load_key(provider)


class Pending:
    """An online transcription running in the background."""

    def __init__(self, owner: "OnlineSTT", future):
        self._owner, self._future = owner, future

    def result(self, timeout: float | None = None, count_miss: bool = True) -> tuple[str, float] | None:
        """The transcript if it arrives within timeout seconds, else None (a late answer counts as a miss)."""
        try:
            value = self._future.result(timeout=timeout)
        except Exception:                          # concurrent.futures.TimeoutError
            if count_miss:
                self._owner.missed()
            return None
        return value

    def done(self) -> bool:
        return self._future.done()


class OnlineSTT:
    def __init__(self, cfg, transport=None, key_loader=None, clock=None):
        self.cfg = cfg
        self._connection = None if transport else _Connection()
        self._transport = transport or self._connection.post
        self._key_loader = key_loader or _load_key
        self._clock = clock or time.monotonic
        self._resting_until = 0.0
        self._misses = 0
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ares-stt")
        self.last_error = ""

    def _key(self) -> str:
        try:
            return self._key_loader("groq") or ""
        except Exception:
            return ""

    def enabled(self) -> bool:
        return bool(self.cfg["voice"].get("stt_online", True))

    def ready(self) -> bool:
        return self.enabled() and self._clock() >= self._resting_until and bool(self._key())

    def _rest(self, reason: str) -> None:
        self.last_error = reason
        self._resting_until = self._clock() + COOLDOWN

    def missed(self) -> None:
        """An answer came too late to use. A few in a row means the connection is too slow right now."""
        self._misses += 1
        if self._misses >= MISSES_BEFORE_REST:
            self._misses = 0
            self._rest("answers arrived too late")

    def warm(self) -> None:
        """Open the connection in the background when speech starts, if online listening is usable."""
        if self._connection is not None and self.ready():
            self._pool.submit(self._connection.warm)

    def start(self, audio, prompt: str | None) -> Pending:
        return Pending(self, self._pool.submit(self.transcribe, audio, prompt))

    def transcribe(self, audio, prompt: str | None) -> tuple[str, float] | None:
        """(text, confidence) from Groq, or None when the local transcript should be used instead."""
        if not self.enabled() or self._clock() < self._resting_until:
            return None
        key = self._key()
        if not key:
            return None
        voice = self.cfg["voice"]
        fields = {"model": voice.get("stt_online_model") or DEFAULT_MODEL,
                  "response_format": "verbose_json", "temperature": "0"}
        language = voice.get("language") or "auto"
        if language != "auto":
            fields["language"] = language
        if prompt:
            fields["prompt"] = prompt
        data, filename, mime = encode(audio)
        body, content_type = _multipart(fields, data, filename, mime)
        headers = {"Authorization": f"Bearer {key}", "Content-Type": content_type, "User-Agent": "ARES"}
        try:
            reply = self._transport(URL, body, headers, TIMEOUT)
        except Exception as error:                # offline, timeout, HTTP error, unreadable answer
            self._rest(f"{type(error).__name__}: {error}")
            return None
        if not isinstance(reply, dict) or not isinstance(reply.get("segments"), list):
            self._rest("unexpected answer")
            return None
        self.last_error = ""
        self._misses = 0
        parts, scores = [], []
        for segment in reply["segments"]:
            if not isinstance(segment, dict):
                continue
            logprob = float(segment.get("avg_logprob", -1.0))
            if float(segment.get("compression_ratio", 1.0)) > 2.4:
                continue
            if float(segment.get("no_speech_prob", 0.0)) > 0.6 and logprob < -1.0:
                continue                          # Whisper's "Thank you." on silence
            text = str(segment.get("text", "")).strip()
            if text:
                parts.append(text)
                scores.append(logprob)
        text = " ".join(parts).strip()
        confidence = math.exp(sum(scores) / len(scores)) if scores else 0.0
        return text, confidence
