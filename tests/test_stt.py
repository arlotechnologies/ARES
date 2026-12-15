"""Online speech to text (Groq Whisper) with a fake transport: no network, no audio device."""
from __future__ import annotations

import io
import math
import unittest
import wave

from ares.stt import COOLDOWN, MISSES_BEFORE_REST, TIMEOUT, OnlineSTT, encode, to_wav


class FakeCfg(dict):
    def __init__(self, **voice):
        super().__init__(voice={"stt_online": True, "stt_online_model": "whisper-large-v3-turbo",
                                "language": "en", **voice})


def segments(*items):
    return {"text": " ".join(t for t, *_ in items),
            "segments": [{"text": t, "avg_logprob": lp, "no_speech_prob": ns, "compression_ratio": 1.2}
                         for t, lp, ns in items]}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class OnlineSTTTest(unittest.TestCase):
    def make(self, reply=None, error=None, key="gsk-test", **voice):
        calls = []

        def transport(url, body, headers, timeout):
            calls.append((url, body, headers, timeout))
            if error:
                raise error
            return reply

        self.clock = Clock()
        stt = OnlineSTT(FakeCfg(**voice), transport=transport, key_loader=lambda provider: key, clock=self.clock)
        return stt, calls

    def test_wav_is_16k_mono_pcm16(self):
        data = to_wav([0.0, 0.5, -0.5, 1.5])
        with wave.open(io.BytesIO(data)) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()), (16000, 1, 2, 4))

    def test_success_returns_text_and_confidence(self):
        stt, calls = self.make(segments(("Open Chrome.", -0.2, 0.01), ("Please.", -0.2, 0.02)))
        text, confidence = stt.transcribe([0.0] * 1600, "ARES")
        self.assertEqual(text, "Open Chrome. Please.")
        self.assertAlmostEqual(confidence, math.exp(-0.2), places=4)
        url, body, headers, timeout = calls[0]
        self.assertTrue(url.endswith("/audio/transcriptions"))
        self.assertEqual(headers["Authorization"], "Bearer gsk-test")
        self.assertIn(b"whisper-large-v3-turbo", body)
        self.assertLessEqual(timeout, TIMEOUT)

    def test_disabled_never_calls(self):
        stt, calls = self.make(segments(("hi", -0.1, 0.0)), stt_online=False)
        self.assertFalse(stt.ready())
        self.assertIsNone(stt.transcribe([0.0] * 1600, None))
        self.assertEqual(calls, [])

    def test_no_key_not_ready(self):
        stt, calls = self.make(segments(("hi", -0.1, 0.0)), key="")
        self.assertFalse(stt.ready())
        self.assertIsNone(stt.transcribe([0.0] * 1600, None))
        self.assertEqual(calls, [])

    def test_error_starts_cooldown(self):
        stt, calls = self.make(error=OSError("offline"))
        self.assertIsNone(stt.transcribe([0.0] * 1600, None))
        self.assertFalse(stt.ready())
        self.assertIsNone(stt.transcribe([0.0] * 1600, None))
        self.assertEqual(len(calls), 1)                    # cooling down: not asked again
        self.clock.now += COOLDOWN + 1
        self.assertTrue(stt.ready())

    def test_bad_json_falls_back(self):
        stt, _ = self.make({"unexpected": True})
        self.assertIsNone(stt.transcribe([0.0] * 1600, None))
        self.assertFalse(stt.ready())

    def test_no_speech_segments_dropped(self):
        stt, _ = self.make(segments(("Thank you.", -1.2, 0.9)))
        self.assertEqual(stt.transcribe([0.0] * 1600, None), ("", 0.0))

    def test_late_answers_rest_after_several(self):
        stt, _ = self.make(segments(("hi", -0.1, 0.0)))
        for _ in range(MISSES_BEFORE_REST - 1):
            stt.missed()
        self.assertTrue(stt.ready())
        stt.missed()
        self.assertFalse(stt.ready())

    def test_background_start(self):
        stt, _ = self.make(segments(("Open Chrome.", -0.1, 0.0)))
        self.assertEqual(stt.start([0.0] * 1600, None).result(30)[0], "Open Chrome.")   # first encode loads PyAV

    def test_encode_prefers_opus(self):
        try:
            import av  # noqa: F401
            import numpy as np
        except ImportError:
            self.skipTest("PyAV is not installed")
        data, name, mime = encode(np.zeros(16000 * 3, dtype=np.float32))
        self.assertEqual((name, mime, data[:4]), ("speech.ogg", "audio/ogg", b"OggS"))
        self.assertLess(len(data), len(to_wav(np.zeros(16000 * 3, dtype=np.float32))) // 4)

    def test_language_sent_unless_auto(self):
        stt, calls = self.make(segments(("hi", -0.1, 0.0)))
        stt.transcribe([0.0] * 1600, None)
        self.assertIn(b'name="language"\r\n\r\nen', calls[0][1])
        stt, calls = self.make(segments(("hi", -0.1, 0.0)), language="auto")
        stt.transcribe([0.0] * 1600, None)
        self.assertNotIn(b'name="language"', calls[0][1])


if __name__ == "__main__":
    unittest.main()
