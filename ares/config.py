"""Settings stored as JSON in the ARES home folder."""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

PERMISSIONS = ("microphone", "files", "apps", "browser", "calendar", "system_settings", "builder")

DEFAULTS = {
    "permissions": {name: False for name in PERMISSIONS},
    "file_roots": [],
    "sandbox_dir": "",
    "search_url": "https://www.google.com/search?q={q}",
    "destructive_limit": 3,
    "dry_run": False,
    "app_aliases": {},
    "llm": {
        "enabled": True,
        "provider": "ollama",
        "base_url": "",
        "url": "http://127.0.0.1:11434",
        "model": "qwen3:4b",
        "keep_alive": -1,
                "think": False,
    },
    "voice": {
        "stt_model": "base",
        "language": "en",
        "follow_up_seconds": 8,
        "tts": "sapi",
        "tts_voice": "",
        "noise_filter": True,
        "owner_only": False,
        "owner_threshold": 0.55,
        "stt_online": True,                    # speech addressed to ARES is transcribed by Groq when a key is stored
        "stt_online_model": "whisper-large-v3-turbo",
    },
    "builder": {"agent_cmd": [], "agent_timeout": 600, "agent_enabled": False},
    "ui": {"port": 8765, "theme": "system", "avatar": False},
    "obsidian": {"enabled": False, "vault": ""},   # ARES's memory as notes in an Obsidian vault
}


def home() -> Path:
    env = os.environ.get("ARES_HOME")
    if env:
        path = Path(env)
    elif sys.platform == "win32":
        path = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ARES"
    else:
        path = Path.home() / ".ares"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _merge(base: dict, extra: dict) -> dict:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = value
    return base


DEFAULTS_VERSION = 5


def _upgrade(data: dict) -> None:
    """Settings that changed meaning in a new version. Applied once to configs saved by an older ARES."""
    if data.get("defaults_version", 1) < 2:
        data["voice"]["language"] = "en"           # a fixed language is about twice as fast as detecting it
        data["llm"]["keep_alive"] = -1             # keep the model loaded while ARES is on
        data["search_url"] = "https://www.google.com/search?q={q}"
    if data.get("defaults_version", 1) < 3:
        llm = data["llm"]
        from .providers import CLOUD
        if llm.get("provider") in CLOUD:          # online used to replace the local model; now it runs beside it
            llm["online"], llm["use_online"] = {"provider": llm["provider"], "model": llm.get("model", "")}, True
            llm.update(provider="ollama", model="qwen3:4b", base_url="")
    if data.get("defaults_version", 1) < 4:
        connectors = data.get("connectors", {})
        enabled = connectors.get("enabled", {})
        builtin = {"calculator", "converter", "clipboard", "dictionary", "timer", "sheets", "whatsapp"}
        for name in enabled:
            if name not in builtin:
                enabled[name] = False
        data.setdefault("builder", {})["agent_enabled"] = False
        data.setdefault("ui", {})["avatar"] = False
    if data.get("defaults_version", 1) < 5:
        data["voice"]["stt_online"] = True        # Groq listening, chosen by the owner on 2026-12-05; falls back locally
    data["defaults_version"] = DEFAULTS_VERSION


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or (home() / "config.json")
        self.data = copy.deepcopy(DEFAULTS)
        if self.path.exists():
            try:
                _merge(self.data, json.loads(self.path.read_text(encoding="utf-8")))
            except (ValueError, OSError):
                pass
        _upgrade(self.data)

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    # permissions -------------------------------------------------
    def allowed(self, permission: str | None) -> bool:
        return permission is None or bool(self.data["permissions"].get(permission))

    def set_permission(self, name: str, value: bool) -> None:
        if name not in PERMISSIONS:
            raise KeyError(f"Unknown permission: {name}")
        self.data["permissions"][name] = bool(value)
        self.save()

    # folders -----------------------------------------------------
    def roots(self) -> list[Path]:
        out = []
        for raw in self.data["file_roots"]:
            try:
                out.append(Path(raw).resolve())
            except OSError:
                continue
        return out

    def set_roots(self, roots: list[str]) -> None:
        clean = []
        for raw in roots:
            raw = str(raw).strip()
            if not raw:
                continue
            path = Path(raw).expanduser().resolve()
            if not path.is_dir():
                raise ValueError(f"Not a folder: {raw}")
            if path.parent == path:
                raise ValueError("A whole drive cannot be an allowed folder")
            if str(path) not in clean:
                clean.append(str(path))
        self.data["file_roots"] = clean
        self.save()

    def sandbox(self) -> Path | None:
        raw = self.data.get("sandbox_dir") or ""
        return Path(raw).resolve() if raw else None

    def set_sandbox(self, raw: str) -> None:
        raw = str(raw).strip()
        if raw:
            path = Path(raw).expanduser().resolve()
            path.mkdir(parents=True, exist_ok=True)
            raw = str(path)
        self.data["sandbox_dir"] = raw
        self.save()
