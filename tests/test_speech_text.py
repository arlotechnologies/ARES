"""Wake-word spellings, dictation clean-up and text made fit to be spoken."""
from __future__ import annotations

import unittest

from ares.textutil import clean_speech, has_wake_word, normalize, speakable


class WakeAliasTest(unittest.TestCase):
    def test_mishearings_wake(self):
        for said in ("Aries, open chrome", "Ares open chrome", "hey Aries open chrome", "Aires, open chrome",
                     "Ayres open chrome", "ARES"):
            self.assertTrue(has_wake_word(said), said)

    def test_alias_removed_from_command(self):
        self.assertEqual(normalize("Aries, open chrome."), "open chrome")
        self.assertEqual(normalize("Hey Aires open chrome"), "open chrome")

    def test_real_names_do_not_wake(self):
        for said in ("Iris open chrome", "Harris is here", "arrested development", "Aristotle said"):
            self.assertFalse(has_wake_word(said), said)


class CleanSpeechTest(unittest.TestCase):
    def test_fillers(self):
        self.assertEqual(clean_speech("Um, open, uh, Chrome."), "open, Chrome.")
        self.assertEqual(clean_speech("ARES, umm what's the hmm weather"), "ARES, what's the weather")

    def test_self_correction(self):
        self.assertEqual(clean_speech("open notepad, no wait, open chrome"), "open chrome")
        self.assertEqual(clean_speech("ARES open notepad no wait open chrome"), "ARES open chrome")
        self.assertEqual(clean_speech("set volume to 30, scratch that, 40"), "40")
        self.assertEqual(clean_speech("play believer, sorry, I mean play thunder"), "play thunder")

    def test_correction_without_tail_keeps_text(self):
        self.assertEqual(clean_speech("open chrome no wait"), "open chrome no wait")

    def test_plain_i_mean_kept(self):
        self.assertEqual(clean_speech("what I mean is the weather"), "what I mean is the weather")

    def test_words_containing_fillers_kept(self):
        self.assertEqual(clean_speech("open the umbrella shop uhaul"), "open the umbrella shop uhaul")


class SpeakableTest(unittest.TestCase):
    def test_strips_markdown_links_emoji(self):
        self.assertEqual(speakable("**Paris** is the capital. See https://x.y/z 🙂"), "Paris is the capital. See")
        self.assertEqual(speakable("# Title\n- one\n- two\n`code`"), "Title. one. two. code")
        self.assertEqual(speakable("Read [the guide](https://a.b) now."), "Read the guide now.")

    def test_spoken_summary_uses_speakable(self):
        from ares.voice import spoken_summary
        self.assertEqual(spoken_summary("**One.** Two. Three."), "One. Two.")


if __name__ == "__main__":
    unittest.main()
