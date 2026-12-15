"""SQLite storage: action log, undo list, learned rules, failed requests, calendar, reminders, memory."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from .config import home

_SCHEMA = """
CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, ts REAL, text TEXT, tool TEXT, args TEXT,
    risk TEXT, outcome TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS undo(id INTEGER PRIMARY KEY, ts REAL, tool TEXT, label TEXT, payload TEXT,
    done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS learned(phrase TEXT PRIMARY KEY, tool TEXT, args TEXT, hits INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS failed(id INTEGER PRIMARY KEY, ts REAL, text TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, title TEXT, start TEXT);
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, due REAL, text TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS memory(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, ts REAL, text TEXT UNIQUE);
"""


class Store:
    def __init__(self, path: Path | str | None = None):
        self.path = str(path or (home() / "ares.db"))
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self.on_memory_change = None    # called after a remembered fact or the home city changes
        with self._lock:
            self._db.executescript(_SCHEMA)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _run(self, sql: str, args: tuple = ()):
        with self._lock:
            cur = self._db.execute(sql, args)
            self._db.commit()
            return cur

    def _all(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, args).fetchall()]

    # log ---------------------------------------------------------
    def log(self, text, tool, args, risk, outcome, message) -> None:
        self._run("INSERT INTO log(ts,text,tool,args,risk,outcome,message) VALUES(?,?,?,?,?,?,?)",
                  (time.time(), text, tool, json.dumps(args or {}, ensure_ascii=False), risk, outcome,
                   (message or "")[:1000]))

    def recent_log(self, limit: int = 100) -> list[dict]:
        return self._all("SELECT * FROM log ORDER BY id DESC LIMIT ?", (int(limit),))

    # undo --------------------------------------------------------
    def push_undo(self, tool: str, label: str, payload: dict) -> int:
        return self._run("INSERT INTO undo(ts,tool,label,payload) VALUES(?,?,?,?)",
                         (time.time(), tool, label, json.dumps(payload, ensure_ascii=False))).lastrowid

    def last_undo(self) -> dict | None:
        rows = self._all("SELECT * FROM undo WHERE done=0 ORDER BY id DESC LIMIT 1")
        if not rows:
            return None
        rows[0]["payload"] = json.loads(rows[0]["payload"])
        return rows[0]

    def mark_undone(self, undo_id: int) -> None:
        self._run("UPDATE undo SET done=1 WHERE id=?", (undo_id,))

    # learned rules ----------------------------------------------
    def learn(self, phrase: str, tool: str, args: dict) -> None:
        self._run("INSERT INTO learned(phrase,tool,args) VALUES(?,?,?) "
                  "ON CONFLICT(phrase) DO UPDATE SET tool=excluded.tool, args=excluded.args",
                  (phrase.lower(), tool, json.dumps(args, ensure_ascii=False)))

    def learned(self, phrase: str) -> tuple[str, dict] | None:
        rows = self._all("SELECT * FROM learned WHERE phrase=?", (phrase.lower(),))
        if not rows:
            return None
        self._run("UPDATE learned SET hits=hits+1 WHERE phrase=?", (phrase.lower(),))
        return rows[0]["tool"], json.loads(rows[0]["args"])

    def all_learned(self) -> list[dict]:
        return [{"phrase": r["phrase"], "tool": r["tool"], "args": json.loads(r["args"]), "hits": r["hits"]}
                for r in self._all("SELECT * FROM learned ORDER BY hits DESC")]

    def forget(self, phrase: str) -> None:
        self._run("DELETE FROM learned WHERE phrase=?", (phrase.lower(),))

    # failed requests --------------------------------------------
    def fail(self, text: str, reason: str) -> None:
        self._run("INSERT INTO failed(ts,text,reason) VALUES(?,?,?)", (time.time(), text, reason))

    def failed(self) -> list[dict]:
        return self._all("SELECT * FROM failed ORDER BY id DESC")

    # calendar ----------------------------------------------------
    def add_event(self, title: str, start_iso: str) -> int:
        return self._run("INSERT INTO events(title,start) VALUES(?,?)", (title, start_iso)).lastrowid

    def delete_event(self, event_id: int) -> None:
        self._run("DELETE FROM events WHERE id=?", (event_id,))

    def events_on(self, day_iso: str) -> list[dict]:
        return self._all("SELECT * FROM events WHERE substr(start,1,10)=? ORDER BY start", (day_iso,))

    def all_events(self) -> list[dict]:
        return self._all("SELECT * FROM events ORDER BY start")

    # reminders ---------------------------------------------------
    def add_reminder(self, due: float, text: str) -> int:
        return self._run("INSERT INTO reminders(due,text) VALUES(?,?)", (due, text)).lastrowid

    def finish_reminder(self, reminder_id: int) -> None:
        self._run("UPDATE reminders SET done=1 WHERE id=?", (reminder_id,))

    def pending_reminders(self) -> list[dict]:
        return self._all("SELECT * FROM reminders WHERE done=0 ORDER BY due")

    # memory ------------------------------------------------------
    def _changed(self) -> None:
        if self.on_memory_change:
            try:
                self.on_memory_change()
            except Exception:
                pass

    def remember(self, key: str, value: str) -> None:
        self._run("INSERT INTO memory(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, value))
        self._changed()

    def recall(self, key: str) -> str | None:
        rows = self._all("SELECT value FROM memory WHERE key=?", (key,))
        return rows[0]["value"] if rows else None

    def forget_key(self, key: str) -> None:
        self._run("DELETE FROM memory WHERE key=?", (key,))
        self._changed()

    # facts the owner asked ARES to remember ----------------------
    def add_fact(self, text: str) -> int:
        row = self._run("INSERT INTO facts(ts,text) VALUES(?,?) ON CONFLICT(text) DO UPDATE SET ts=excluded.ts",
                        (time.time(), text)).lastrowid
        self._changed()
        return row

    def facts(self) -> list[dict]:
        return self._all("SELECT id, ts, text FROM facts ORDER BY id")

    def count_facts(self) -> int:
        return self._all("SELECT COUNT(*) AS n FROM facts")[0]["n"]

    def delete_fact(self, fact_id: int) -> bool:
        gone = self._run("DELETE FROM facts WHERE id=?", (int(fact_id),)).rowcount > 0
        if gone:
            self._changed()
        return gone

    def forget_facts(self, words: str) -> int:
        """Delete every fact that contains all the given words (case ignored). Returns how many went."""
        import re as _re
        stop = {"that", "the", "a", "an", "my", "i", "am", "is", "about", "me", "what", "you", "know"}
        keys = [w for w in _re.findall(r"[\w']+", words.lower()) if w not in stop]
        if not keys:
            return 0
        gone = [f["id"] for f in self.facts() if all(k in f["text"].lower() for k in keys)]
        for fact_id in gone:
            self.delete_fact(fact_id)
        return len(gone)
