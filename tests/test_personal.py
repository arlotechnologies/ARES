"""Small talk, remembered facts, the home city, the morning briefing and live web answers. No real network."""
from __future__ import annotations

import json
import unittest
import urllib.error
from unittest import mock

from ares.builtin_connectors import news, weather
from ares.registry import ToolError
from ares.textutil import normalize
from ares.tools import personal, web
from tests.helpers import EngineCase


class RoutingTest(EngineCase):
    def route(self, text):
        found = self.engine.router.route(normalize(text))
        return (found.tool, found.args) if found else None

    def test_small_talk(self):
        self.assertEqual(self.route("Hi!"), ("small_talk", {"kind": "greeting"}))
        self.assertEqual(self.route("hello ARES"), ("small_talk", {"kind": "greeting"}))
        self.assertEqual(self.route("Thank you."), ("small_talk", {"kind": "thanks"}))
        self.assertEqual(self.route("how are you"), ("small_talk", {"kind": "how"}))
        self.assertEqual(self.route("who are you"), ("small_talk", {"kind": "who"}))
        self.assertEqual(self.route("good night"), ("small_talk", {"kind": "night"}))

    def test_memory_phrases(self):
        self.assertEqual(self.route("remember that my sister's name is Priya"),
                         ("remember_fact", {"text": "my sister's name is Priya"}))
        self.assertEqual(self.route("forget my sister's name"), ("forget_fact", {"text": "my sister's name"}))
        self.assertEqual(self.route("what do you know about me"), ("recall_facts", {}))
        self.assertEqual(self.route("my city is Hyderabad"), ("set_home_city", {"city": "Hyderabad"}))
        self.assertIsNone(self.route("remember to call mom"))          # a to-do, left to the model
        self.assertEqual(self.route("remind me in 5 minutes to stretch")[0], "reminder")

    def test_briefing_and_live(self):
        self.assertEqual(self.route("Good morning, ARES")[0], "briefing")
        self.assertEqual(self.route("brief me")[0], "briefing")
        self.assertEqual(self.route("who won the match yesterday"),
                         ("web_answer", {"question": "who won the match yesterday"}))
        self.assertEqual(self.route("what's the price of gold today")[0], "web_answer")
        self.assertEqual(self.route("who is Sundar Pichai")[0], "look_up")
        self.assertEqual(self.route("what time is it")[0], "clock")


class SmallTalkWithoutModelTest(EngineCase):
    def test_greeting_and_thanks_answer_with_no_model(self):
        for said, expect in (("hi", "Hi!"), ("thanks", "You're welcome.")):
            response = self.engine.handle(said)
            self.assertEqual(response.kind, "done", said)
            self.assertTrue(response.text.startswith(expect), response.text)


class MemoryTest(EngineCase):
    def test_remember_recall_forget(self):
        self.assertEqual(self.engine.handle("remember that my sister's name is Priya").text, "Okay, I'll remember that.")
        self.engine.handle("remember I am vegetarian")
        self.assertEqual([f["text"] for f in self.store.facts()],
                         ["My sister's name is Priya.", "I am vegetarian."])
        said = self.engine.handle("what do you know about me").text
        self.assertIn("Your sister's name is Priya.", said)
        self.assertIn("You are vegetarian.", said)
        self.assertEqual(self.engine.handle("forget my sister's name").text, "Done, I've forgotten that.")
        self.assertEqual([f["text"] for f in self.store.facts()], ["I am vegetarian."])
        self.assertIn("didn't have anything", self.engine.handle("forget my car").text)

    def test_same_fact_kept_once(self):
        self.engine.handle("remember my birthday is 4 May")
        self.engine.handle("remember that my birthday is 4 May")
        self.assertEqual(self.store.count_facts(), 1)

    def test_limit(self):
        for i in range(personal.MAX_FACTS):
            self.store.add_fact(f"Fact number {i}.")
        with self.assertRaises(ToolError):
            personal._remember({"text": "one more thing"}, self.engine.ctx)

    def test_city_and_profile(self):
        self.engine.handle("I live in pune")
        self.assertEqual(self.store.recall("home_city"), "Pune")
        self.store.add_fact("I am vegetarian.")
        self.assertEqual(personal.profile(self.store), "Lives in Pune. I am vegetarian.")

    def test_profile_reaches_the_model(self):
        from ares.brain import Brain
        sent = []

        def transport(path, payload, timeout):
            if path == "/api/chat":
                sent.append(payload)
                return {"message": {"content": json.dumps({"tool": "none", "args": {}, "reply": "Try paneer."})}}
            return {}

        self.cfg["llm"]["provider"] = "ollama"
        self.cfg["llm"]["use_online"] = False
        brain = Brain(self.cfg, self.engine.registry, transport=transport)
        self.engine.brain = brain
        self.store.add_fact("I am vegetarian.")
        brain._ask("what should I cook tonight")
        user = sent[-1]["messages"][-1]["content"]
        self.assertTrue(user.startswith("About the user: I am vegetarian.\nNow: "), user)


class BriefingTest(EngineCase):
    def test_full_briefing(self):
        self.store.remember("home_city", "Hyderabad")
        self.store.add_event("Team call", "2026-12-08T10:00")
        with mock.patch.object(weather, "today", return_value="In Hyderabad it's 24 degrees and clear."), \
             mock.patch.object(news, "top", return_value=["One", "Two", "Three"]), \
             mock.patch("ares.tools.calendar._calendar_read",
                        return_value=mock.Mock(message="Today you have Team call at 10 AM.")):
            text = personal._briefing({}, self.engine.ctx).message
        self.assertRegex(text, r"^Good (?:morning|afternoon|evening)! It's \d{1,2}:\d\d [AP]M on ")
        self.assertIn("24 degrees", text)
        self.assertIn("Team call", text)
        self.assertIn("In the news: One; Two; Three.", text)

    def test_no_city_asks_for_one(self):
        with mock.patch.object(news, "top", side_effect=OSError("offline")):
            text = personal._briefing({}, self.engine.ctx).message
        self.assertIn("my city is", text)
        self.assertNotIn("In the news", text)


class WebAnswerTest(unittest.TestCase):
    def test_clean(self):
        raw = "**India won** by 5 wickets【1†L10-L12】 on Sunday . They chased 280【2†L3】."
        self.assertEqual(web.clean_web_answer(raw), "India won by 5 wickets on Sunday. They chased 280.")
        long = " ".join(f"Sentence number {i} is here." for i in range(30))
        self.assertLessEqual(len(web.clean_web_answer(long)), 330)

    def test_answer(self):
        calls = []

        def transport(body, key):
            calls.append(body)
            return {"choices": [{"message": {"content": "Gold is about 7,800 rupees a gram today【0†L1】."}}]}

        with mock.patch("ares.providers.load_key", return_value="k"), mock.patch.object(web, "WEB_TRANSPORT", transport):
            result = web._web_answer({"question": "price of gold"}, None)
        self.assertEqual(result.message, "Gold is about 7,800 rupees a gram today.")
        self.assertEqual(calls[0]["tools"], [{"type": "browser_search"}])
        self.assertEqual(calls[0]["model"], web.WEB_MODEL)

    def test_no_key(self):
        with mock.patch("ares.providers.load_key", return_value=None):
            with self.assertRaises(ToolError) as caught:
                web._web_answer({"question": "who won"}, None)
        self.assertIn("Groq key", str(caught.exception))

    def test_errors(self):
        def denied(body, key):
            raise urllib.error.HTTPError("u", 401, "no", {}, None)

        def offline(body, key):
            raise OSError("down")

        with mock.patch("ares.providers.load_key", return_value="k"):
            for transport, words in ((denied, "did not accept"), (offline, "internet")):
                with mock.patch.object(web, "WEB_TRANSPORT", transport):
                    with self.assertRaises(ToolError) as caught:
                        web._web_answer({"question": "who won"}, None)
                self.assertIn(words, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
