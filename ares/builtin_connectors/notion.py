"""Notion & Notes connector: quick scratchpad notes and instant Notion creation."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
import urllib.parse
import webbrowser

from ..config import home

from ._web import call

CONNECTOR = {
    "name": "notion",
    "title": "Notion & Quick Notes",
    "description": "Search your Notion pages and add notes to them; quick notes also work offline.",
    "note": "Create an internal integration in Notion, paste its token, then share the pages ARES may use with it.",
    "fields": [{"name": "token", "label": "integration token", "secret": True,
                "help": "https://www.notion.so/profile/integrations", "placeholder": "ntn_…"}],
}
NOTION = "https://api.notion.com/v1"
_VERSION = {"Notion-Version": "2022-06-28"}


def _title(page: dict) -> str:
    for prop in (page.get("properties") or {}).values():
        if prop.get("type") == "title":
            return "".join(t.get("plain_text", "") for t in prop.get("title", [])) or "Untitled"
    return "Untitled"


def check(api) -> str:
    me = call("GET", NOTION + "/users/me", api.need("token"), headers=_VERSION, service="Notion")
    return f"Connected as {me.get('name') or 'your integration'}"

def _notes_file() -> Path:
    p = home() / "ares_notes.json"
    if not p.exists():
        p.write_text("[]", encoding="utf-8")
    return p

def _load_notes() -> list[dict]:
    try:
        return json.loads(_notes_file().read_text(encoding="utf-8"))
    except Exception:
        return []

def _save_notes(notes: list[dict]) -> None:
    _notes_file().write_text(json.dumps(notes, indent=2, ensure_ascii=False), encoding="utf-8")


def register(api) -> None:
    def add_note(args, ctx):
        text = args["text"].strip()
        tags = args.get("tag", "general").strip()
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        notes = _load_notes()
        entry = {"id": len(notes) + 1, "time": now, "tag": tags, "text": text}
        notes.append(entry)
        _save_notes(notes)
        return api.ok(f"Saved note #{entry['id']}: '{text[:60]}...'")

    def list_notes(args, ctx):
        notes = _load_notes()
        if not notes:
            return api.ok("You have no saved notes yet.")
        recent = notes[-5:]
        summary = "; ".join(f"#{n['id']} [{n['tag']}]: {n['text']}" for n in reversed(recent))
        return api.ok(f"Found {len(notes)} notes. Recent: {summary[:800]}", data=recent)

    def open_notion(args, ctx):
        page = args.get("page", "").strip()
        if page:
            encoded = urllib.parse.quote(page)
            # Try web search/jump in notion
            webbrowser.open(f"https://www.notion.so/search?query={encoded}")
            return api.ok(f"Opening Notion search for '{page}'.")
        else:
            webbrowser.open("https://www.notion.so")
            return api.ok("Opened Notion.")

    api.tool(
        name="notes_add",
        description="Add a quick note, thought, or idea to your local notebook",
        risk="reversible",
        permission=None,
        run=add_note,
        preview=lambda a: f"Save note: \"{a.get('text', '')[:80]}\"?",
        params={"text": {"type": "string", "maxLength": 1000}, "tag": {"type": "string", "maxLength": 30}},
        required=("text",),
        examples=("take a note buy milk tonight", "save note idea for new video tag work"),
    )

    api.tool(
        name="notes_list",
        description="List the most recent quick notes you saved",
        risk="read_only",
        permission=None,
        run=list_notes,
        preview=lambda a: "Show your saved notes?",
        params={},
        required=(),
        examples=("show my notes", "list notes", "what notes do I have"),
    )

    api.tool(
        name="notion_open",
        description="Open Notion workspace or search Notion",
        risk="read_only",
        permission="browser",
        run=open_notion,
        preview=lambda a: f"Open Notion" + (f" for '{a.get('page')}'?" if a.get('page') else "?"),
        params={"page": {"type": "string", "maxLength": 100}},
        required=(),
        examples=("open notion", "search notion for roadmaps"),
    )

    def search(args, ctx):
        found = call("POST", NOTION + "/search", api.need("token"), {"query": args.get("query", ""), "page_size": 8,
                     "filter": {"property": "object", "value": "page"}}, headers=_VERSION, service="Notion").get("results", [])
        if not found:
            return api.ok("No Notion pages matched. Share the page with your ARES integration if it is missing.", data=[])
        titles = [_title(p) for p in found]
        return api.ok("Notion pages: " + "; ".join(titles), data=[{"title": t, "url": p.get("url")} for t, p in zip(titles, found)])

    def append(args, ctx):
        token = api.need("token")
        wanted = args["page"].strip().lower()
        pages = call("POST", NOTION + "/search", token, {"query": args["page"], "page_size": 10,
                     "filter": {"property": "object", "value": "page"}}, headers=_VERSION, service="Notion").get("results", [])
        exact = [p for p in pages if _title(p).lower() == wanted] or pages
        if not exact:
            raise api.fail(f"I couldn't find a Notion page called {args['page']} that ARES may use.")
        page = exact[0]
        block = {"object": "block", "type": "paragraph",
                 "paragraph": {"rich_text": [{"type": "text", "text": {"content": args["text"][:1900]}}]}}
        call("PATCH", f"{NOTION}/blocks/{page['id']}/children", token, {"children": [block]}, headers=_VERSION, service="Notion")
        return api.ok(f"Added it to {_title(page)} in Notion.")

    api.tool(name="notion_search", description="Find pages in my Notion workspace by title", risk="read_only",
             permission="browser", run=search, preview=lambda a: f"Search Notion for {a.get('query', 'pages')}?",
             params={"query": {"type": "string", "maxLength": 100}}, examples=("find my roadmap page in notion",))
    api.tool(name="notion_append", description="Add a line of text to the end of one of my Notion pages", risk="destructive",
             permission="browser", run=append,
             preview=lambda a: f"Add to the Notion page \"{a.get('page')}\": \"{a.get('text', '')[:120]}\"?",
             params={"page": {"type": "string", "maxLength": 100}, "text": {"type": "string", "maxLength": 1900}},
             required=("page", "text"), examples=("add call the bank to my notion todo page",))

