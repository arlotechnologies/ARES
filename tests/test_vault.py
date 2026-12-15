"""The Obsidian vault: About me written from ARES and read back after edits, daily notes, and setup. Temp folders only."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from unittest import mock

from ares import vault as vault_mod
from ares.builtin_connectors import news
from ares.tools import personal
from ares.vault import parse_about, render_about
from tests.helpers import EngineCase


class VaultCase(EngineCase):
    def setUp(self):
        super().setUp()
        self.path = self.tmp / "My Vault"
        self.vault = self.engine.vault
        self.vault.enable(self.path)
        self.about = self.path / "ARES" / "About me.md"

    def edit(self, text):
        time.sleep(0.02)                    # a different modified time, as a real edit would have
        self.about.write_text(text, encoding="utf-8")


class FormatTest(VaultCase):
    def test_round_trip(self):
        text = render_about("Hyderabad", ["My sister's name is Priya.", "I am vegetarian."])
        self.assertEqual(parse_about(text), ("Hyderabad", ["My sister's name is Priya.", "I am vegetarian."]))
        self.assertTrue(text.startswith("---\ntags: [ares, memory]"))

    def test_hand_edits(self):
        text = "# About me\nSome words I added.\n## City\n- Pune\n\n## Facts\n* likes chai\n- [x] has a dog called Max\n## Other\n- not a fact\n"
        self.assertEqual(parse_about(text), ("Pune", ["likes chai", "has a dog called Max"]))


class SyncTest(VaultCase):
    def test_setup_makes_the_vault(self):
        self.assertTrue((self.path / ".obsidian").is_dir())
        self.assertTrue((self.path / "ARES" / "Conversations").is_dir())
        self.assertTrue(self.about.exists())
        self.assertTrue(self.cfg["obsidian"]["enabled"])
        self.assertIn("obsidian://open?path=", self.vault.open_uri())

    def test_ares_writes_the_note(self):
        self.engine.handle("remember that my sister's name is Priya")
        self.engine.handle("my city is Hyderabad")
        self.assertEqual(parse_about(self.about.read_text(encoding="utf-8")), ("Hyderabad", ["My sister's name is Priya."]))
        self.engine.handle("forget my sister's name")
        self.assertEqual(parse_about(self.about.read_text(encoding="utf-8"))[1], [])

    def test_obsidian_edits_reach_ares(self):
        self.engine.handle("remember I am vegetarian")
        self.edit(render_about("Pune", ["I am vegetarian.", "my dog is called Max"]))
        said = self.engine.handle("what do you know about me").text
        self.assertIn("You live in Pune.", said)
        self.assertIn("My dog is called Max.".replace("My", "Your"), said)
        self.edit(render_about("", ["my dog is called Max"]))
        self.engine.handle("hi")
        self.assertEqual([f["text"] for f in self.store.facts()], ["My dog is called Max."])
        self.assertIsNone(self.store.recall("home_city"))

    def test_deleted_note_is_written_again(self):
        self.engine.handle("remember I am vegetarian")
        self.about.unlink()
        self.engine.handle("hi")
        self.assertIn("I am vegetarian.", self.about.read_text(encoding="utf-8"))
        self.assertEqual(self.store.count_facts(), 1)

    def test_existing_note_wins_when_switched_on(self):
        other = self.tmp / "Old Vault"
        (other / "ARES").mkdir(parents=True)
        (other / "ARES" / "About me.md").write_text(render_about("Delhi", ["I play guitar."]), encoding="utf-8")
        self.store.add_fact("I am vegetarian.")
        self.vault.enable(other)
        self.assertEqual([f["text"] for f in self.store.facts()], ["I play guitar."])
        self.assertEqual(self.store.recall("home_city"), "Delhi")

    def test_off_means_untouched(self):
        self.vault.disable()
        before = self.about.read_text(encoding="utf-8")
        self.engine.handle("remember I am vegetarian")
        self.assertEqual(self.about.read_text(encoding="utf-8"), before)
        self.assertEqual(self.store.count_facts(), 1)


class DailyNotesTest(VaultCase):
    def test_conversations(self):
        self.engine.handle("hi")
        self.engine.handle("thanks")
        day = next((self.path / "ARES" / "Conversations").glob("*.md")).read_text(encoding="utf-8")
        self.assertIn("# Conversations — ", day)
        self.assertRegex(day, r"\*\*\d\d:\d\d You:\*\* hi\n\n\*\*ARES:\*\* Hi! What can I do for you\? _\(small talk\)_")
        self.assertEqual(day.count("**ARES:**"), 2)

    def test_no_conversations_without_history(self):
        self.engine.sessions.set_enabled(False)
        self.engine.handle("hi")
        self.assertEqual(list((self.path / "ARES" / "Conversations").glob("*.md")), [])

    def test_briefing(self):
        with mock.patch.object(news, "top", return_value=[]):
            text = personal._briefing({}, self.engine.ctx).message
        note = next((self.path / "ARES" / "Briefings").glob("*.md")).read_text(encoding="utf-8")
        self.assertIn(text, note)


class RegisterTest(EngineCase):
    def test_adds_the_vault_once(self):
        appdata = self.tmp / "AppData"
        with mock.patch.dict(os.environ, {"APPDATA": str(appdata)}):
            path = self.tmp / "V"
            self.assertTrue(vault_mod.register(path))
            self.assertTrue(vault_mod.register(path))
        data = json.loads((appdata / "obsidian" / "obsidian.json").read_text(encoding="utf-8"))
        self.assertEqual([v["path"] for v in data["vaults"].values()], [str(path)])

    def test_default_is_in_documents(self):
        self.assertEqual(vault_mod.default_path().name, "ARES Vault")


class ServerRouteTest(EngineCase):
    def test_memories_reports_obsidian(self):
        status = self.engine.vault.status()
        self.assertFalse(status["enabled"])
        self.assertTrue(status["vault"].endswith("ARES Vault"))
        self.assertEqual(status["open_uri"], "")
