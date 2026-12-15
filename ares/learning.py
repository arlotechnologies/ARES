"""Learning. ARES already learns on this laptop: when the intelligence engine works out a request and you
confirm it, that phrase becomes an instant rule. Packs let people share those rules, opt-in only.

A pack holds phrase -> action pairs and nothing personal: rules whose details are free text (names, file
names, messages, searches) are left out, and so are phrases with digits, @ or slashes. Importing never
overrides your own rules, skips actions that do not exist, and never imports risky (destructive) ones.
"""
from __future__ import annotations

import json
import re
import urllib.request

from .config import home
from .registry import Risk, ToolError

_PERSONAL = re.compile(r"[0-9@/\\]")
SAFE_TYPES = ("integer", "number", "boolean")


def _shareable(rule: dict, registry) -> bool:
    if rule["tool"] not in registry or _PERSONAL.search(rule["phrase"]):
        return False
    tool = registry.get(rule["tool"])
    if tool.risk in (Risk.DESTRUCTIVE, Risk.FORBIDDEN):
        return False
    for name, value in rule["args"].items():
        spec = tool.params.get(name, {})
        if spec.get("type") in SAFE_TYPES or "enum" in spec or name == "app":
            continue
        return False                                    # free text could be personal: keep it on this laptop
    return True


def export_pack(store, registry) -> tuple[str, int]:
    rules = [{"phrase": r["phrase"], "tool": r["tool"], "args": r["args"]} for r in store.all_learned() if _shareable(r, registry)]
    path = home() / "ares-learned-pack.json"
    path.write_text(json.dumps({"ares_pack": 1, "rules": rules}, indent=1, ensure_ascii=False), encoding="utf-8")
    return str(path), len(rules)


def import_pack(store, registry, text: str) -> int:
    try:
        data = json.loads(text)
    except ValueError:
        raise ToolError("That is not an ARES pack.") from None
    if not isinstance(data, dict) or data.get("ares_pack") != 1 or not isinstance(data.get("rules"), list):
        raise ToolError("That is not an ARES pack.")
    added = 0
    for rule in data["rules"][:2000]:
        if not isinstance(rule, dict) or not isinstance(rule.get("phrase"), str) or not isinstance(rule.get("args"), dict):
            continue
        rule = {"phrase": rule["phrase"].strip().lower()[:200], "tool": str(rule.get("tool", "")), "args": rule["args"]}
        if not rule["phrase"] or not _shareable(rule, registry) or store.learned(rule["phrase"]):
            continue
        try:
            registry.validate(rule["tool"], rule["args"])
        except ToolError:
            continue
        store.learn(rule["phrase"], rule["tool"], rule["args"])
        added += 1
    return added


def fetch(url: str) -> str:
    if not url.startswith("https://"):
        raise ToolError("Packs are only downloaded over https.")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ARES"}), timeout=20) as reply:
        return reply.read(2_000_000).decode("utf-8")
