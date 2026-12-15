import numpy as np

from ares import voiceguard
from ares.voiceguard import Guard

from .helpers import EngineCase


class GuardTest(EngineCase):
    def setUp(self):
        super().setUp()
        self.guard = Guard(self.cfg)
        self._ready = voiceguard.ready
        voiceguard.ready = lambda: True
        # A stand-in voiceprint model: the "voice" is whichever direction the audio's first samples point.
        self.guard.embed = lambda audio: np.asarray(audio[:4], dtype=np.float32) / (np.linalg.norm(audio[:4]) or 1)

    def tearDown(self):
        voiceguard.ready = self._ready
        super().tearDown()

    def voice(self, direction, seconds=2.0):
        audio = np.zeros(int(16000 * seconds), dtype=np.float32)
        audio[:4] = direction
        return audio

    def test_owner_only_is_off_by_default_and_needs_enrolment(self):
        self.assertFalse(self.guard.settings["owner_only"])
        self.assertTrue(self.guard.settings["noise_filter"])
        self.assertEqual(self.guard.is_owner(self.voice([0, 1, 0, 0])), (True, 1.0))
        with self.assertRaises(ValueError):
            self.guard.set(owner_only=True)

    def test_enrol_then_reject_another_voice(self):
        self.guard.start_enrolment()
        owner = [1, 0.1, 0, 0]
        self.assertEqual(self.guard.add_sample(self.voice(owner, 0.4)), 3)   # too short: ignored
        for left in (2, 1, 0):
            self.assertEqual(self.guard.add_sample(self.voice(owner)), left)
        self.assertTrue(self.guard.enrolled())
        self.guard.set(owner_only=True)
        ok, score = self.guard.is_owner(self.voice([1, 0.12, 0, 0]))
        self.assertTrue(ok)
        ok, score = self.guard.is_owner(self.voice([0, 0, 1, 0]))
        self.assertFalse(ok)
        self.guard.forget()
        self.assertFalse(self.guard.enrolled())
        self.assertFalse(self.guard.settings["owner_only"])

    def test_strictness_is_clamped(self):
        self.guard.set(threshold=5)
        self.assertEqual(self.guard.settings["threshold"], 0.8)
        self.guard.set(threshold=0)
        self.assertEqual(self.guard.settings["threshold"], 0.4)
