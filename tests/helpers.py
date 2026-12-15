"""Shared test setup: a temporary ARES home, fake desktop context, no real side effects."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from ares import winutil
from ares.config import Config
from ares.core import Engine
from ares.store import Store


class FakeDesk:
    def __init__(self):
        self.last_file = None
        self.last_folder = None
        self.last_site = None
        self.selection: list[str] = []
        self.window = (4242, "Untitled - Notepad")

    def start(self): pass
    def stop(self): pass
    def target_window(self): return self.window
    def selected_files(self): return list(self.selection)
    def front_folder(self): return None


class EngineCase(unittest.TestCase):
    """Engine with every permission on, one allowed folder, and the Recycle Bin replaced by a fake."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ares-test-")).resolve()
        os.environ["ARES_HOME"] = str(self.tmp / "home")
        self.root = self.tmp / "Allowed"
        self.root.mkdir()
        self.outside = self.tmp / "Outside"
        self.outside.mkdir()
        self.cfg = Config()
        for name in self.cfg["permissions"]:
            self.cfg["permissions"][name] = True
        self.cfg["file_roots"] = [str(self.root)]
        self.cfg["sandbox_dir"] = str(self.tmp / "Sandbox")
        (self.tmp / "Sandbox").mkdir()
        self.cfg["llm"]["enabled"] = False
        self.store = Store()
        self.desk = FakeDesk()
        self.events = []
        self.engine = Engine(self.cfg, self.store, self.desk, notify=self.events.append)

        # Fake Recycle Bin so tests never touch the real one.
        self.bin = self.tmp / "Bin"
        self.bin.mkdir()
        self.binned: dict[str, str] = {}
        self._real = (winutil.recycle, winutil.restore_from_recycle, winutil.known_folder)

        def fake_recycle(paths):
            for raw in paths:
                target = self.bin / f"{len(self.binned)}-{Path(raw).name}"
                shutil.move(raw, target)
                self.binned[raw] = str(target)

        def fake_restore(paths):
            count = 0
            for raw in paths:
                if raw in self.binned:
                    shutil.move(self.binned.pop(raw), raw)
                    count += 1
            return count

        def fake_known(name):
            folder = self.root / (winutil.folder_key(name) or name).capitalize()
            folder.mkdir(exist_ok=True)
            return folder

        winutil.recycle, winutil.restore_from_recycle, winutil.known_folder = fake_recycle, fake_restore, fake_known

    def tearDown(self):
        winutil.recycle, winutil.restore_from_recycle, winutil.known_folder = self._real
        self.store.close()
        os.environ.pop("ARES_HOME", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def say(self, text, confidence=1.0):
        return self.engine.handle(text, confidence)

    def make(self, name, text="hello", folder=None):
        path = (folder or self.root) / name
        path.write_text(text, encoding="utf-8")
        return path
