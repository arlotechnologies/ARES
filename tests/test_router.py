import unittest
from datetime import datetime

from ares import router
from ares.registry import Risk
from ares.router import LAST, SELECTED, Router
from ares.textutil import find_number, has_wake_word, is_no, is_stop, is_yes, normalize, parse_when
from ares.tools import build_registry

NOW = datetime(2026, 11, 10, 14, 0)  # a Tuesday

CATALOGUE = [
    ("Open Chrome", "open_app", {"app": "Chrome"}),
    ("Open Notepad", "open_app", {"app": "Notepad"}),
    ("Go to youtube.com", "open_url", {"url": "youtube.com"}),
    ("Search for laptops", "web_search", {"query": "laptops"}),
    ("What's on my calendar today", "calendar_read", {"day": "today"}),
    ("What time is it", "clock", {}),
    ("Show my downloads folder", "open_folder", {"folder": "downloads"}),
    ("Read this file", "read_file", {"path": SELECTED}),
    ("Volume to 30", "set_volume", {"level": 30}),
    ("Mute", "mute", {"on": True}),
    ("Brightness to 60", "set_brightness", {"level": 60}),
    ("Switch to dark mode", "set_theme", {"mode": "dark"}),
    ("Create a folder called Project", "create_folder", {"name": "Project"}),
    ("Create a note", "create_file", {}),
    ("Move this file to Documents", "move_file", {"path": SELECTED, "dest": "Documents"}),
    ("Rename it to report", "rename_file", {"path": LAST, "new_name": "report"}),
    ("Add a meeting tomorrow at 5", "calendar_create", {"title": "meeting", "start": "2026-11-11T17:00"}),
    ("Remind me in 10 minutes", "reminder", {"seconds": 600, "text": "Reminder"}),
    ("Close this window", "close_window", {}),
    ("Minimise everything", "show_desktop", {}),
    ("Take a screenshot", "screenshot", {}),
    ("Change the font size", "set_font_size", {}),
    ("Delete this file", "delete_files", {"paths": [SELECTED]}),
    ("Empty the downloads folder", "delete_files", {"folder": "downloads"}),
    ("Build me a to-do web app", "build_project", {"description": "to-do web app"}),
]

VARIANTS = [
    ("ARES, open Chrome please", "open_app", {"app": "Chrome"}),
    ("hey ARES can you launch calculator", "open_app", {"app": "calculator"}),
    ("open wikipedia.org", "open_url", {"url": "wikipedia.org"}),
    ("google best pizza near me", "web_search", {"query": "best pizza near me"}),
    ("set the volume to thirty", "set_volume", {"level": 30}),
    ("turn the volume up", "set_volume", {"delta": 10}),
    ("turn up the volume by 20", "set_volume", {"delta": 20}),
    ("volume down", "set_volume", {"delta": -10}),
    ("unmute", "mute", {"on": False}),
    ("light mode", "set_theme", {"mode": "light"}),
    ("make a new folder named Taxes in documents", "create_folder", {"name": "Taxes", "parent": "documents"}),
    ("write a note saying buy milk", "create_file", {"text": "buy milk"}),
    ("move report.txt to desktop", "move_file", {"path": "report.txt", "dest": "desktop"}),
    ("delete old.txt", "delete_files", {"paths": ["old.txt"]}),
    ("remind me to call mom in 2 hours", "reminder", {"seconds": 7200, "text": "call mom"}),
    ("schedule dentist on friday at 10 am", "calendar_create", {"title": "dentist", "start": "2026-11-13T10:00"}),
    ("any meetings tomorrow", "calendar_read", {"day": "tomorrow"}),
    ("show desktop", "show_desktop", {}),
    ("make the text bigger", "set_font_size", {}),
    ("make a notes app", "build_project", {"description": "notes web app"}),
    # spellings the speech model really produced for "volume to thirty" and "add a meeting"
    ("volume 230", "set_volume", {"level": 30}),
    ("at a meeting tomorrow at 5pm", "calendar_create", {"title": "meeting", "start": "2026-11-11T17:00"}),
    ("ARES, open the downloads folder", "open_folder", {"folder": "downloads"}),
]

# Written without a native-speaker review; these pin the current behaviour.
HINDI_TELUGU = [
    ("chrome kholo", "open_app", {"app": "chrome"}),
    ("क्रोम खोलो", "open_app", {"app": "chrome"}),
    ("chrome open cheyyi", "open_app", {"app": "chrome"}),
    ("క్రోమ్ తెరువు", "open_app", {"app": "chrome"}),
    ("notepad open karo", "open_app", {"app": "notepad"}),
    ("volume 30 karo", "set_volume", {"level": 30}),
    ("आवाज़ 30 करो", "set_volume", {"level": 30}),
    ("आवाज 30 करो", "set_volume", {"level": 30}),
    ("వాల్యూమ్ 30 కి పెట్టు", "set_volume", {"level": 30}),
    ("volume 30 ki pettu", "set_volume", {"level": 30}),
    ("awaaz kam karo", "set_volume", {"delta": -10}),
    ("brightness 60 karo", "set_brightness", {"level": 60}),
    ("mute karo", "mute", {"on": True}),
    ("mute cheyyi", "mute", {"on": True}),
    ("time kya hai", "clock", {}),
    ("time entha", "clock", {}),
    ("कितने बजे हैं", "clock", {}),
    ("టైం ఎంత", "clock", {}),
    ("downloads folder kholo", "open_folder", {"folder": "downloads"}),
    ("downloads folder teruvu", "open_folder", {"folder": "downloads"}),
    ("laptops search karo", "web_search", {"query": "laptops"}),
    ("youtube.com kholo", "open_url", {"url": "youtube.com"}),
    ("ye file hatao", "delete_files", {"paths": [SELECTED]}),
    ("यह फ़ाइल हटाओ", "delete_files", {"paths": [SELECTED]}),
    ("ee file delete cheyyi", "delete_files", {"paths": [SELECTED]}),
    ("ye file documents mein daalo", "move_file", {"path": SELECTED, "dest": "documents"}),
    ("dark mode karo", "set_theme", {"mode": "dark"}),
    ("screenshot lo", "screenshot", {}),
    ("10 minute baad yaad dilao", "reminder", {"seconds": 600, "text": "Reminder"}),
    ("ye window band karo", "close_window", {}),
    ("Project naam ka folder banao", "create_folder", {"name": "Project"}),
]


class RouterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = build_registry()
        cls.router = Router(cls.registry)
        cls._now = router._now
        router._now = lambda: NOW

    @classmethod
    def tearDownClass(cls):
        router._now = cls._now

    def check(self, cases):
        for phrase, tool, args in cases:
            with self.subTest(phrase=phrase):
                route = self.router.route(normalize(phrase))
                self.assertIsNotNone(route, f"no route for {phrase!r}")
                self.assertEqual(route.tool, tool)
                self.assertEqual(route.args, args)

    def test_catalogue_25(self):
        self.assertEqual(len(CATALOGUE), 25)
        self.check(CATALOGUE)

    def test_variants(self):
        self.check(VARIANTS)

    def test_hindi_telugu(self):
        self.assertGreaterEqual(len(HINDI_TELUGU), 20)
        self.check(HINDI_TELUGU)

    def test_unknown_goes_nowhere(self):
        for phrase in ("tell me a joke", "what is the capital of France", "asdf qwer"):
            self.assertIsNone(self.router.route(normalize(phrase)), phrase)

    def test_file_names_are_not_websites(self):
        route = self.router.route(normalize("open report.txt"))
        self.assertNotEqual(route.tool, "open_url")

    def test_suggestions(self):
        hints = self.router.suggestions("take a screen shot now")
        self.assertIn("Take a screenshot", hints)

    def test_every_tool_is_complete(self):
        for tool in self.registry.all():
            with self.subTest(tool=tool.name):
                self.assertIsInstance(tool.risk, Risk)
                self.assertTrue(tool.examples, "needs example phrases")
                self.assertTrue(callable(tool.preview) and callable(tool.run))
                self.assertTrue(tool.description)

    def test_examples_route_to_their_own_tool(self):
        for tool in self.registry.all():
            for example in tool.examples:
                with self.subTest(example=example):
                    route = self.router.route(normalize(example))
                    self.assertIsNotNone(route)
                    self.assertEqual(route.tool, tool.name)


class TextTest(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize("  Hey ARES,  open Chrome, please. "), "open Chrome")
        self.assertEqual(normalize("go to youtube.com."), "go to youtube.com")
        self.assertEqual(normalize("ARES"), "")
        self.assertEqual(normalize("Aries"), "")              # Whisper's spelling of the spoken name (2026-12-05)
        self.assertEqual(normalize("Iris"), "Iris")

    def test_wake_word(self):
        self.assertTrue(has_wake_word("ARES, open chrome"))
        self.assertTrue(has_wake_word("hey ARES what time is it"))
        self.assertTrue(has_wake_word("Aries, open chrome"))
        self.assertFalse(has_wake_word("Iris, open chrome"))
        self.assertFalse(has_wake_word("open chrome"))
        self.assertFalse(has_wake_word("my sign is ARES"))

    def test_numbers(self):
        self.assertEqual(find_number("volume to thirty five"), 35)
        self.assertEqual(find_number("set it to 80 percent"), 80)
        self.assertEqual(find_number("आवाज़ ३० करो"), 30)
        self.assertIsNone(find_number("volume up"))

    def test_stop_is_whole_utterance_only(self):
        for word in ("stop", "Stop!", "ARES stop", "ruko", "रुको", "aagu", "ఆగు"):
            self.assertTrue(is_stop(word), word)
        for phrase in ("don't stop the music", "stop the timer app", "bus stop near me"):
            self.assertFalse(is_stop(phrase), phrase)

    def test_yes_no(self):
        for word in ("yes", "haan", "हाँ", "avunu", "అవును", "confirm"):
            self.assertTrue(is_yes(word, strict=True), word)
        for word in ("ok", "sure", "theek hai", "sare"):
            self.assertTrue(is_yes(word), word)
            self.assertFalse(is_yes(word, strict=True), word)
        for word in ("no", "nahi", "नहीं", "vaddu", "వద్దు", "cancel"):
            self.assertTrue(is_no(word), word)

    def test_parse_when(self):
        cases = {
            "meeting tomorrow at 5": (datetime(2026, 11, 11, 17, 0), "meeting"),
            "dentist on friday at 10 am": (datetime(2026, 11, 13, 10, 0), "dentist"),
            "lunch today at 12:30": (datetime(2026, 11, 10, 12, 30), "lunch"),
            "call at 9 pm": (datetime(2026, 11, 10, 21, 0), "call"),
            "review on 20 november at 3 pm": (datetime(2026, 11, 20, 15, 0), "review"),
            "meeting kal 5 baje": (datetime(2026, 11, 11, 17, 0), "meeting"),
            "standup at 9 am": (datetime(2026, 11, 11, 9, 0), "standup"),  # 9 am has passed today
        }
        for text, (when, rest) in cases.items():
            with self.subTest(text=text):
                got, left = parse_when(text, NOW)
                self.assertEqual(got, when)
                self.assertEqual(left, rest)
        self.assertEqual(parse_when("a folder called 5", NOW)[0], None)


if __name__ == "__main__":
    unittest.main()


class PlayAndSitesTest(unittest.TestCase):
    """Real complaints: YouTube searched the web, and follow-ups searched the whole sentence."""

    def setUp(self):
        self.router = Router(build_registry())

    def route(self, text):
        return self.router.route(normalize(text))

    def test_youtube_plays_the_song_only(self):
        for phrase in ("open youtube and play believer", "play believer on youtube", "youtube pe believer chalao",
                       "ARES, open YouTube and play Believer"):
            with self.subTest(phrase=phrase):
                r = self.route(phrase)
                self.assertEqual((r.tool, r.args["query"].lower()), ("play_youtube", "believer"))

    def test_plain_play_uses_spotify(self):
        r = self.route("play shape of you")
        self.assertEqual((r.tool, r.args), ("play_music", {"query": "shape of you"}))

    def test_search_inside_youtube(self):
        for phrase in ("in youtube search lofi music", "on youtube, search lofi music", "search lofi music on youtube"):
            with self.subTest(phrase=phrase):
                r = self.route(phrase)
                self.assertEqual((r.tool, r.args), ("web_search", {"query": "lofi music", "site": "youtube"}))

    def test_open_youtube_is_the_site_not_a_guess(self):
        r = self.route("open youtube")
        self.assertEqual((r.tool, r.args), ("open_url", {"url": "youtube"}))
        self.assertEqual(self.route("open spotify").tool, "open_app")      # Spotify has a real app


class SiteToolsTest(unittest.TestCase):
    def test_no_dead_addresses(self):
        from ares.registry import ToolError
        from ares.tools import web
        with self.assertRaises(ToolError):
            web.clean_url("youtube")                 # a bare word is never opened as https://youtube
        with self.assertRaises(ToolError):
            web.clean_url("my song name")
        self.assertEqual(web.clean_url("wikipedia.org"), "https://wikipedia.org")
        for name, url in web.SITES.items():
            with self.subTest(site=name):
                self.assertTrue(url.startswith("https://"))

    def test_first_video_from_results_page(self):
        from ares.tools import web
        html = 'xx{"videoRenderer":{"videoId":"7wtfhZwyrcc","thumbnail":{}}}{"videoId":"aaaaaaaaaaa"}'
        self.assertEqual(web.first_video(html), "7wtfhZwyrcc")
        self.assertIsNone(web.first_video("no videos here"))

