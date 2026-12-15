"""Session history, kept on this laptop only, in <ARES home>/Sessions.

Every time ARES runs is a session (a new one also starts after 30 idle minutes). Each session is
two files with the same name:
  2026-11-16 09-30-12.jsonl   one line per exchange, read by the History screen
  2026-11-16 09-30-12.md      the same conversation, readable in any text editor

The summary ("what was done, what was not") is worked out from the exchanges themselves, so it is
always accurate and needs no language model. Nothing here leaves the laptop.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from .config import home

IDLE_SPLIT = 30 * 60
_ID = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}$")
_DONE = {"done", "chat"}
_NOT_DONE = {"refused", "error", "unknown", "cancelled", "clarify"}


def folder() -> Path:
    path = home() / "Sessions"
    path.mkdir(parents=True, exist_ok=True)
    return path


class Sessions:
    def __init__(self, cfg):
        self.cfg = cfg
        self._lock = threading.Lock()
        self._current: str | None = None
        self._last = 0.0

    def enabled(self) -> bool:
        return bool(self.cfg.data.get("history", {}).get("enabled", True))

    def set_enabled(self, value: bool) -> None:
        self.cfg.data.setdefault("history", {})["enabled"] = bool(value)
        self.cfg.save()

    # ------------------------------------------------------------ writing
    def record(self, said: str, response, source: str = "") -> None:
        """Add one exchange: what the user said and how ARES answered."""
        if not self.enabled() or not said:
            return
        now = time.time()
        entry = {"t": round(now, 1), "said": said[:500], "kind": response.kind, "reply": (response.text or "")[:800],
                 "tool": response.tool or "", "ms": getattr(response, "ms", None)}
        with self._lock:
            if self._current is None or now - self._last > IDLE_SPLIT:
                self._current = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H-%M-%S")
                self._markdown_header(self._current, now)
            self._last = now
            base = folder() / self._current
            with open(base.with_suffix(".jsonl"), "a", encoding="utf-8") as out:
                out.write(json.dumps(entry, ensure_ascii=False) + "\n")
            with open(base.with_suffix(".md"), "a", encoding="utf-8") as out:
                clock = datetime.fromtimestamp(now).strftime("%H:%M")
                action = f" _({entry['tool'].replace('_', ' ')}, {response.kind})_" if entry["tool"] else f" _({response.kind})_"
                out.write(f"**{clock} You:** {entry['said']}\n\n**ARES:** {entry['reply']}{action}\n\n")

    @staticmethod
    def _markdown_header(session: str, now: float) -> None:
        stamp = datetime.fromtimestamp(now).strftime("%A %d %B %Y, %H:%M")
        (folder() / f"{session}.md").write_text(f"# ARES session, {stamp}\n\n", encoding="utf-8")

    # ------------------------------------------------------------ reading
    @staticmethod
    def _entries(session: str) -> list[dict]:
        if not _ID.match(session):
            raise KeyError("Unknown session")
        path = folder() / f"{session}.jsonl"
        if not path.exists():
            raise KeyError("Unknown session")
        out = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    @staticmethod
    def summarize(entries: list[dict]) -> dict:
        done = [e for e in entries if e.get("kind") in _DONE]
        not_done = [e for e in entries if e.get("kind") in _NOT_DONE]
        tools: dict[str, int] = {}
        for e in done:
            if e.get("tool"):
                tools[e["tool"]] = tools.get(e["tool"], 0) + 1
        start = entries[0]["t"] if entries else 0
        end = entries[-1]["t"] if entries else 0
        return {
            "requests": len(entries),
            "done": len(done),
            "not_done": len(not_done),
            "minutes": max(1, round((end - start) / 60)) if entries else 0,
            "top": sorted(tools, key=lambda k: -tools[k])[:4],
            "done_items": [e["reply"] for e in done if e.get("tool")][:6],
            "not_done_items": [{"said": e["said"], "why": e["reply"]} for e in not_done][:6],
        }

    def list(self, limit: int = 60) -> list[dict]:
        out = []
        for path in sorted(folder().glob("*.jsonl"), reverse=True)[:limit]:
            session = path.stem
            try:
                entries = self._entries(session)
            except KeyError:
                continue
            if not entries:
                continue
            summary = self.summarize(entries)
            out.append({"id": session, "started": entries[0]["t"], "first": entries[0]["said"], **summary,
                        "current": session == self._current})
        return out

    def get(self, session: str) -> dict:
        entries = self._entries(session)
        return {"id": session, "entries": entries, **self.summarize(entries)}

    def delete(self, session: str) -> None:
        self._entries(session)                       # checks the name and that it exists
        with self._lock:
            for suffix in (".jsonl", ".md"):
                (folder() / f"{session}{suffix}").unlink(missing_ok=True)
            if session == self._current:
                self._current = None
