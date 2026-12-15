"""Obsidian vault: what ARES remembers, kept as Markdown notes you can read and edit in Obsidian.

    <vault>/ARES/About me.md               your city and the facts ARES remembers. Two-way: edit or delete a
                                           line in Obsidian and ARES picks it up the next time you talk to it.
    <vault>/ARES/Conversations/<day>.md    every exchange that day (only while History's "Keep history" is on)
    <vault>/ARES/Briefings/<day>.md        each morning briefing

The vault is an ordinary folder on this laptop; Obsidian is only a reader and editor for it. A vault that can't
be written (a locked file, a missing drive) never stops ARES answering.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

FOLDER = "ARES"
ABOUT = "About me.md"
MAX_FACTS = 40
_BULLET = re.compile(r"^\s*[-*+]\s+(?:\[[ xX]\]\s+)?(.+?)\s*$")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.+?)\s*#*\s*$")


def default_path() -> Path:
    """Documents\\ARES Vault (Documents may be the OneDrive one)."""
    profile = Path(os.environ.get("USERPROFILE") or Path.home())
    for documents in (profile / "OneDrive" / "Documents", profile / "Documents"):
        if documents.is_dir():
            return documents / "ARES Vault"
    return profile / "ARES Vault"


def render_about(city: str, facts: list[str], now: datetime | None = None) -> str:
    now = now or datetime.now()
    lines = ["---", "tags: [ares, memory]", f"updated: {now:%Y-%m-%d %H:%M}", "---", "# About me", "",
             "What ARES remembers about you. Edit this note in Obsidian: add a line starting with \"- \" under "
             "Facts, change or delete one, or change your city. ARES picks it up the next time you talk to it.",
             "", "## City", city or "", "", "## Facts"]
    lines += [f"- {fact}" for fact in facts] or [""]
    return "\n".join(lines).rstrip("\n") + "\n"


def parse_about(text: str) -> tuple[str, list[str]]:
    """(city, facts) from an About me note, however the owner edited it. Unknown sections are ignored."""
    section, city, facts = "", "", []
    in_front = False
    for number, line in enumerate((text or "").splitlines()):
        if number == 0 and line.strip() == "---":
            in_front = True
            continue
        if in_front:
            in_front = line.strip() != "---"
            continue
        heading = _HEADING.match(line)
        if heading:
            section = heading.group(1).strip().lower()
            continue
        if section == "city" and not city and line.strip():
            city = _BULLET.sub(r"\1", line).strip()[:60]
        elif section == "facts":
            bullet = _BULLET.match(line)
            if bullet and bullet.group(1).strip():
                facts.append(bullet.group(1).strip())
    return city, facts


class Vault:
    def __init__(self, cfg, store):
        self.cfg = cfg
        self.store = store
        self._lock = threading.RLock()
        self._seen: tuple[int, int] | None = None   # (mtime_ns, size) of About me when ARES last wrote or read it
        self._quiet = False                          # applying the owner's edits: don't write them straight back

    # ------------------------------------------------------------ where
    def settings(self) -> dict:
        return self.cfg.data.setdefault("obsidian", {"enabled": False, "vault": ""})

    def root(self) -> Path | None:
        s = self.settings()
        if not s.get("enabled") or not s.get("vault"):
            return None
        return Path(s["vault"])

    def _ares(self) -> Path | None:
        root = self.root()
        return root / FOLDER if root else None

    def about_path(self) -> Path | None:
        folder = self._ares()
        return folder / ABOUT if folder else None

    def open_uri(self) -> str:
        path = self.about_path()
        return "obsidian://open?path=" + quote(str(path), safe="") if path else ""

    def status(self) -> dict:
        s = self.settings()
        return {"enabled": bool(s.get("enabled")), "vault": s.get("vault") or str(default_path()),
                "open_uri": self.open_uri()}

    # ------------------------------------------------------------ setup
    def enable(self, vault: str | os.PathLike | None = None) -> dict:
        path = Path(vault).expanduser() if vault else default_path()
        if not path.is_absolute():
            raise ValueError("Give the vault's full folder path.")
        (path / ".obsidian").mkdir(parents=True, exist_ok=True)
        for sub in ("Conversations", "Briefings"):
            (path / FOLDER / sub).mkdir(parents=True, exist_ok=True)
        self.settings().update(enabled=True, vault=str(path))
        self.cfg.save()
        with self._lock:
            self._seen = None
            about = self.about_path()
            if about.exists():
                self.pull()            # an existing note wins: it may hold the owner's edits
            self.push()
        return self.status()

    def disable(self) -> dict:
        self.settings()["enabled"] = False
        self.cfg.save()
        return self.status()

    # ------------------------------------------------------------ About me, both ways
    def _stat(self, path: Path) -> tuple[int, int] | None:
        try:
            st = path.stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def push(self, *_ignored) -> None:
        """Write About me from what ARES remembers. Called whenever a fact or the city changes."""
        path = self.about_path()
        if path is None or self._quiet:
            return
        with self._lock:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                text = render_about(self.store.recall("home_city") or "", [f["text"] for f in self.store.facts()])
                temp = path.with_name(f".{path.name}.{secrets.token_hex(3)}.tmp")
                temp.write_text(text, encoding="utf-8")
                os.replace(temp, path)
                self._seen = self._stat(path)
            except OSError:
                pass

    def pull(self) -> bool:
        """If About me was changed outside ARES (in Obsidian), make ARES match it. True when something changed."""
        path = self.about_path()
        if path is None:
            return False
        with self._lock:
            seen = self._stat(path)
            if seen is None:                  # deleted or never written: write it again
                self.push()
                return False
            if seen == self._seen:
                return False
            try:
                city, wanted = parse_about(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                return False
            from .tools.personal import clean_fact
            wanted = list(dict.fromkeys(f for f in (clean_fact(w) for w in wanted) if len(f) >= 4))[:MAX_FACTS]
            changed = False
            self._quiet = True
            try:
                have = {f["text"]: f["id"] for f in self.store.facts()}
                for text, fact_id in have.items():
                    if text not in wanted:
                        self.store.delete_fact(fact_id)
                        changed = True
                for text in wanted:
                    if text not in have:
                        self.store.add_fact(text)
                        changed = True
                city = " ".join(city.split()).strip(" .")
                if city != (self.store.recall("home_city") or ""):
                    if city:
                        self.store.remember("home_city", city)
                    else:
                        self.store.forget_key("home_city")
                    changed = True
            finally:
                self._quiet = False
            self._seen = seen
            return changed

    # ------------------------------------------------------------ daily notes (one way)
    def _append(self, sub: str, title: str, block: str) -> None:
        folder = self._ares()
        if folder is None:
            return
        now = datetime.now()
        path = folder / sub / f"{now:%Y-%m-%d}.md"
        with self._lock:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                new = not path.exists()
                with open(path, "a", encoding="utf-8") as out:
                    if new:
                        out.write(f"---\ntags: [ares, {sub.lower()}]\ndate: {now:%Y-%m-%d}\n---\n"
                                  f"# {title} — {now:%A} {now.day} {now:%B %Y}\n\n")
                    out.write(block)
            except OSError:
                pass

    def log(self, said: str, response) -> None:
        if not said or not getattr(response, "text", ""):
            return
        tool = f" _({response.tool.replace('_', ' ')})_" if getattr(response, "tool", None) else ""
        reply = re.sub(r"\n+", " ", response.text)[:800]
        self._append("Conversations", "Conversations",
                     f"**{datetime.now():%H:%M} You:** {said[:500]}\n\n**ARES:** {reply}{tool}\n\n")

    def briefing(self, text: str) -> None:
        self._append("Briefings", "Briefing", f"## {datetime.now():%H:%M}\n\n{text}\n\n")


# ---------------------------------------------------------------- Obsidian's own list of vaults
def register(path: Path) -> bool:
    """Add the vault to Obsidian's vault list so Obsidian offers it. Returns False if Obsidian keeps no list here."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return False
    config = Path(appdata) / "obsidian" / "obsidian.json"
    try:
        data = json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
    except (OSError, ValueError):
        return False
    vaults = data.setdefault("vaults", {})
    target = os.path.normcase(str(path))
    if any(os.path.normcase(v.get("path", "")) == target for v in vaults.values()):
        return True
    vaults[secrets.token_hex(8)] = {"path": str(path), "ts": int(time.time() * 1000), "open": True}
    try:
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        return False
    return True
