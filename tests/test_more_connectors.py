import unittest

from ares.builtin_connectors import dictionary, news, timer, weather
from ares.registry import Risk

from .helpers import EngineCase

NEW = ("music", "windows", "power", "wifi", "weather", "news", "translate", "dictionary", "timer")


class NewConnectorsTest(EngineCase):
    def test_all_load_without_errors_and_stay_off_by_default(self):
        status = {c["name"]: c for c in self.engine.connectors.status()}
        for name in NEW:
            with self.subTest(name=name):
                self.assertIn(name, status)
                self.assertFalse(status[name]["enabled"])
        for name in NEW:
            self.engine.connectors.set_enabled(name, True)
        status = {c["name"]: c for c in self.engine.connectors.status()}
        for name in NEW:
            with self.subTest(name=name):
                self.assertEqual(status[name]["error"], "")
                self.assertTrue(status[name]["tools"])

    def test_risk_tiers(self):
        for name in NEW:
            self.engine.connectors.set_enabled(name, True)
        reg = self.engine.registry
        self.assertEqual(reg.get("power_off").risk, Risk.DESTRUCTIVE)
        self.assertEqual(reg.get("radio_switch").risk, Risk.REVERSIBLE)
        self.assertEqual(reg.get("media_control").risk, Risk.READ_ONLY)

    def test_shutdown_needs_explicit_yes(self):
        self.engine.connectors.set_enabled("power", True)
        from ares.router import Route
        r = self.engine._propose(Route("power_off", {"action": "restart"}, source="llm"), "restart please", 1.0)
        self.assertEqual(r.kind, "confirm")
        self.assertIn("Restart", r.text)
        self.assertEqual(self.say("ok").kind, "confirm")        # "ok" is not enough for a destructive action
        self.say("no")

    def test_permission_gates_connector_tools(self):
        self.engine.connectors.set_enabled("power", True)
        self.cfg["permissions"]["system_settings"] = False
        from ares.router import Route
        r = self.engine._propose(Route("power_lock", {}, source="llm"), "lock it", 1.0)
        self.assertEqual(r.kind, "refused")


class ParsersTest(unittest.TestCase):
    def test_weather_sentence(self):
        text = weather.describe({"name": "Hyderabad"}, {
            "current": {"temperature_2m": 27.6, "weather_code": 2},
            "daily": {"temperature_2m_max": [31.2], "temperature_2m_min": [21.4], "precipitation_probability_max": [40]}})
        self.assertEqual(text, "In Hyderabad it's 28 degrees and partly cloudy. Today: high 31, low 21. 40% chance of rain.")

    def test_news_titles_drop_publisher(self):
        xml = ("<rss><channel><item><title>Rain expected tomorrow - The Hindu</title></item>"
               "<item><title>India wins &amp; celebrates - NDTV</title></item></channel></rss>")
        self.assertEqual(news.headlines(xml), ["Rain expected tomorrow", "India wins & celebrates"])

    def test_dictionary_meaning(self):
        entries = [{"word": "ephemeral", "meanings": [{"partOfSpeech": "adjective",
                    "definitions": [{"definition": "Lasting a very short time."}]}]}]
        self.assertEqual(dictionary.meaning(entries), "Ephemeral, as a adjective: Lasting a very short time.")

    def test_stopwatch_words(self):
        self.assertEqual(timer.spoken(3725), "1 hour 2 minutes 5 seconds")
        self.assertEqual(timer.spoken(0.4), "less than a second")
