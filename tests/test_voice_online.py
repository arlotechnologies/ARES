"""Which transcriber the voice loop uses, and that room speech never goes online. No microphone, no network."""
from __future__ import annotations

import time
import unittest

try:
    import numpy as np
except ImportError:                      # the voice packages are optional
    np = None

from tests.helpers import EngineCase


class FakeGuard:
    enrolling = False
    settings = {"owner_only": False, "noise_filter": False}

    def clean(self, audio):
        return audio

    def is_owner(self, audio):
        return True, 1.0


class FakeOnline:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def ready(self):
        return self.reply is not None

    def enabled(self):
        return True

    def transcribe(self, audio, prompt):
        self.calls += 1
        return self.reply

    def warm(self):
        pass

    def start(self, audio, prompt):
        value = self.transcribe(audio, prompt)

        class Done:
            def result(self, timeout=None, count_miss=True):
                return value

            def done(self):
                return True
        return Done()


@unittest.skipUnless(np is not None, "numpy is not installed")
class VoiceOnlineTest(EngineCase):
    def make(self, local, online):
        from ares.voice import VoiceLoop
        loop = VoiceLoop(self.engine)
        loop.guard = FakeGuard()
        loop.online = FakeOnline(online)
        self.local_calls = 0

        def fake_local(audio, command_context=True):
            self.local_calls += 1
            return local
        loop._local = fake_local
        self.acted = []
        loop._act = lambda text, confidence: self.acted.append(text)
        loop._chime = lambda: None
        loop._worker = None

        class Inline:                     # run the action thread at once
            def __init__(self, target, args=(), **_):
                self.target, self.args = target, args

            def start(self):
                self.target(*self.args)

            def is_alive(self):
                return False
        import ares.voice as voice
        self._thread = voice.threading.Thread
        voice.threading.Thread = Inline
        self.addCleanup(setattr, voice.threading, "Thread", self._thread)
        return loop

    def audio(self):
        return np.full(16000, 0.3, dtype=np.float32)

    def test_room_speech_stays_local(self):
        loop = self.make(("the weather is nice today", 0.8), ("THE WEATHER IS NICE", 0.9))
        loop._heard(self.audio())
        self.assertEqual(loop.online.calls, 0)
        self.assertEqual(self.acted, [])

    def test_addressed_speech_uses_online_text(self):
        loop = self.make(("Aries open crow", 0.7), ("ARES, open Chrome.", 0.9))
        loop._heard(self.audio())
        self.assertEqual(loop.online.calls, 1)
        self.assertEqual(self.acted, ["ARES, open Chrome."])

    def test_awake_goes_straight_online(self):
        loop = self.make(("open crow", 0.7), ("Open Chrome.", 0.9))
        loop._awake_until = time.time() + 5
        loop._heard(self.audio())
        self.assertEqual(loop.online.calls, 1)              # local runs alongside as the backup
        self.assertEqual(self.acted, ["Open Chrome."])

    def test_online_failure_uses_local(self):
        loop = self.make(("open chrome", 0.7), None)
        loop._awake_until = time.time() + 5
        loop._heard(self.audio())
        self.assertEqual(self.local_calls, 1)
        self.assertEqual(self.acted, ["open chrome"])

    def test_fillers_removed_before_wake_check(self):
        loop = self.make(("Um, ARES, uh, open notepad, no wait, open chrome", 0.7), None)
        loop._heard(self.audio())
        self.assertEqual(self.acted, ["ARES, open chrome"])

    def test_endpointing_values(self):
        from ares import voice
        self.assertEqual((voice.SILENCE_END, voice.MAX_SENTENCE), (1.0, 30.0))


if __name__ == "__main__":
    unittest.main()
