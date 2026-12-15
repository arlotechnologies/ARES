"""Faster spoken replies: the reply is read out of a JSON answer still arriving, spoken a sentence at a time,
and a long first sentence is cut so the voice starts sooner. No model, no audio."""
from __future__ import annotations

import json
import unittest

from ares import voice
from ares.brain import Brain, partial_reply
from tests.helpers import EngineCase


class PartialReplyTest(unittest.TestCase):
    def test_reply_so_far(self):
        self.assertIsNone(partial_reply('{"tool": "open_app", "args": {"app": "chrome"}'))
        self.assertIsNone(partial_reply('{"tool": "none", "args": {}'))
        self.assertEqual(partial_reply('{"tool": "none", "args": {}, "reply": "It is sun'), "It is sun")
        self.assertEqual(partial_reply('{"tool":"none","args":{},"reply":"Done."}'), "Done.")

    def test_escapes(self):
        self.assertEqual(partial_reply(r'{"tool":"none","reply":"She said \"hi\" ét'), 'She said "hi" ét')
        self.assertEqual(partial_reply('{"tool":"none","reply":"Half \\'), "Half ")       # escape not finished
        self.assertEqual(partial_reply('{"tool":"none","reply":"x \\u00'), "x ")


class SpeechPartsTest(unittest.TestCase):
    def test_long_first_sentence_is_cut_at_a_comma(self):
        text = ("The Eiffel Tower is in Paris, and it was finished in 1889 for the World's Fair held there. "
                "It is 330 metres tall, which is very tall.")
        self.assertEqual(voice.speech_parts(text), [
            "The Eiffel Tower is in Paris,", "and it was finished in 1889 for the World's Fair held there.",
            "It is 330 metres tall, which is very tall."])

    def test_short_first_sentence_kept(self):
        self.assertEqual(voice.speech_parts("Sure, done. Anything else?"), ["Sure, done.", "Anything else?"])
        self.assertEqual(voice.speech_parts("x" * 80 + ", y"), ["x" * 80 + ", y"])    # comma too near the end


class FakeStream(voice.SpeechStream):
    def __init__(self):
        super().__init__()
        self.added = []

    def add(self, sentence):
        self.added.append(sentence)


class FakeSpeaker:
    def __init__(self, streams=True):
        self.streams = streams
        self.made = []

    def stream(self):
        if not self.streams:
            return None
        self.made.append(FakeStream())
        return self.made[-1]


class FakeLoop:
    def __init__(self, streams=True):
        self.speaker = FakeSpeaker(streams)
        self._said = (0.0, "")


class ReplyFeedTest(unittest.TestCase):
    def test_sentences_go_out_as_they_finish(self):
        loop = FakeLoop()
        feed = voice.ReplyFeed(loop)
        feed.update("It's sunny")
        self.assertFalse(feed.started.is_set())
        feed.update("It's sunny today. Highs of")
        self.assertTrue(feed.started.is_set())
        stream = loop.speaker.made[0]
        self.assertEqual(stream.added, ["It's sunny today."])
        feed.update("It's sunny today. Highs of 31. Take a hat")
        self.assertTrue(feed.finish("It's sunny today. Highs of 31. Take a hat."))
        self.assertEqual(stream.added, ["It's sunny today.", "Highs of 31."])   # two sentences, like spoken_summary
        self.assertTrue(stream.closed)
        self.assertIn("highs of 31", loop._said[1])

    def test_short_answer_spoken_at_finish(self):
        loop = FakeLoop()
        feed = voice.ReplyFeed(loop)
        feed.update("Four")
        self.assertFalse(feed.finish("Four."))          # nothing streamed: the caller speaks it as usual
        self.assertEqual(loop.speaker.made, [])

    def test_windows_voice_cannot_stream(self):
        loop = FakeLoop(streams=False)
        feed = voice.ReplyFeed(loop)
        feed.update("One. Two. Three")
        self.assertFalse(feed.finish("One. Two. Three."))


class BrainStreamTest(EngineCase):
    def test_partial_replies_reach_the_listener(self):
        answer = json.dumps({"tool": "none", "args": {}, "reply": "Paris is the capital. It is lovely."})
        chunks = [answer[i:i + 7] for i in range(0, len(answer), 7)]

        def stream(path, payload, timeout):
            self.assertTrue(payload["stream"])
            for piece in chunks:
                yield {"message": {"content": piece}, "done": False}
            yield {"message": {"content": ""}, "done": True}

        def transport(path, payload, timeout):
            return {}                                   # /api/tags: the local model is running

        self.cfg["llm"]["provider"] = "ollama"
        self.cfg["llm"]["use_online"] = False
        brain = Brain(self.cfg, self.engine.registry, transport=transport, stream_transport=stream)
        seen = []
        brain.on_partial = seen.append
        self.assertEqual(brain._ask("capital of france")["reply"], "Paris is the capital. It is lovely.")
        self.assertEqual(seen[-1], "Paris is the capital. It is lovely.")
        self.assertTrue(any(s.startswith("Paris is") and len(s) < 30 for s in seen))
        self.assertEqual(seen, sorted(seen, key=len))   # only ever grows

    def test_no_listener_no_stream(self):
        def stream(path, payload, timeout):
            raise AssertionError("should not stream")

        def transport(path, payload, timeout):
            if path == "/api/chat":
                return {"message": {"content": json.dumps({"tool": "none", "args": {}, "reply": "Hi."})}}
            return {}

        self.cfg["llm"]["provider"] = "ollama"
        self.cfg["llm"]["use_online"] = False
        brain = Brain(self.cfg, self.engine.registry, transport=transport, stream_transport=stream)
        self.assertEqual(brain._ask("hello there friend")["reply"], "Hi.")


if __name__ == "__main__":
    unittest.main()
