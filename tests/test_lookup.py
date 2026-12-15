"""The Wikipedia look-up tool, its fast rules, and the voice-assistant answer style. No real network."""
from __future__ import annotations

import unittest
from unittest import mock

from ares.registry import ToolError
from ares.tools import web
from tests.helpers import EngineCase


def fake_fetch(pages):
    def fetch(url):
        for key, value in pages.items():
            if key in url:
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f"unexpected url {url}")
    return fetch


TAJ = {
    "opensearch": ["taj mahal", ["Taj Mahal"], [""], ["https://en.wikipedia.org/wiki/Taj_Mahal"]],
    "page/summary/Taj_Mahal": {"type": "standard", "title": "Taj Mahal",
                               "extract": "The Taj Mahal is an ivory-white marble mausoleum in Agra, India. "
                                          "It was commissioned in 1631 by Shah Jahan. It is a UNESCO site."},
}


class SummaryTest(unittest.TestCase):
    def test_first_two_sentences(self):
        self.assertEqual(web.summary_sentences("A is b. C is d. E is f."), "A is b. C is d.")
        self.assertEqual(web.summary_sentences("Dr. No is a film. It came out in 1962. More."),
                         "Dr. No is a film. It came out in 1962.")

    def test_lookup_returns_summary(self):
        with mock.patch.object(web, "_fetch", fake_fetch(TAJ)):
            result = web._look_up({"query": "the taj mahal"}, None)
        self.assertEqual(result.message, "The Taj Mahal is an ivory-white marble mausoleum in Agra, India. "
                                         "It was commissioned in 1631 by Shah Jahan.")

    def test_disambiguation(self):
        pages = {"opensearch": ["mercury", ["Mercury"], [""], [""]],
                 "page/summary/Mercury": {"type": "disambiguation", "extract": "Mercury may refer to:"}}
        with mock.patch.object(web, "_fetch", fake_fetch(pages)):
            result = web._look_up({"query": "mercury"}, None)
        self.assertIn("couldn't find a clear answer", result.message)
        self.assertNotIn("may refer to", result.message)

    def test_nothing_found(self):
        with mock.patch.object(web, "_fetch", fake_fetch({"opensearch": ["zzqx", [], [], []]})):
            result = web._look_up({"query": "zzqx"}, None)
        self.assertEqual(result.message, "I couldn't find anything about zzqx.")

    def test_offline(self):
        with mock.patch.object(web, "_fetch", fake_fetch({"opensearch": OSError("down")})):
            with self.assertRaises(ToolError) as caught:
                web._look_up({"query": "taj mahal"}, None)
        self.assertIn("internet", str(caught.exception))


class LookupRoutingTest(EngineCase):
    def route(self, text):
        from ares.textutil import normalize
        found = self.engine.router.route(normalize(text))
        return found.tool if found else None

    def test_rules(self):
        self.assertEqual(self.route("who is Sundar Pichai"), "look_up")
        self.assertEqual(self.route("ARES, who was Abdul Kalam?"), "look_up")
        self.assertEqual(self.route("tell me about the Taj Mahal"), "look_up")
        self.assertEqual(self.engine.router.route("tell me about the taj mahal").args, {"query": "the taj mahal"})

    def test_other_rules_still_win(self):
        self.assertEqual(self.route("what time is it"), "clock")
        self.assertNotEqual(self.route("what is 2+2"), "look_up")   # the calculator connector is off in tests
        self.assertNotEqual(self.route("tell me about my battery"), "look_up")

    def test_engine_answers(self):
        with mock.patch.object(web, "_fetch", fake_fetch(TAJ)):
            response = self.engine.handle("tell me about the taj mahal")
        self.assertEqual(response.kind, "done")
        self.assertTrue(response.text.startswith("The Taj Mahal"))


class PersonaTest(unittest.TestCase):
    def test_prompt(self):
        from ares.brain import Brain
        from ares.config import Config
        from ares.tools import build_registry
        system = Brain(Config.__new__(Config), build_registry())._system
        self.assertIn("look_up", system)
        self.assertNotIn("polite and formal", system)
        self.assertIn("Lead with the answer", system)


if __name__ == "__main__":
    unittest.main()
