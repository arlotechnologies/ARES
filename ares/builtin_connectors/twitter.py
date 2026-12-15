"""Twitter / X connector: search tweets, trends, and compose posts."""
from __future__ import annotations

import urllib.parse
import webbrowser

CONNECTOR = {
    "name": "twitter",
    "title": "X (Twitter)",
    "description": "Compose tweets, search hashtags, and inspect trending topics on X.",
    "note": "Drafts the tweet directly in X / Twitter with your account; you confirm and post.",
}


def register(api) -> None:
    def compose(args, ctx):
        text = args.get("text", "").strip()
        encoded = urllib.parse.quote(text)
        url = f"https://twitter.com/intent/tweet?text={encoded}"
        webbrowser.open(url)
        return api.ok(f"Opened tweet composer with \"{text[:60]}\". Press Post to send.")

    def search(args, ctx):
        query = args["query"].strip()
        encoded = urllib.parse.quote(query)
        webbrowser.open(f"https://twitter.com/search?q={encoded}&f=live")
        return api.ok(f"Opened Twitter search for '{query}'.")

    def trends(args, ctx):
        webbrowser.open("https://twitter.com/explore/tabs/trending")
        return api.ok("Opened trending topics on X.")

    api.tool(
        name="twitter_compose",
        description="Compose a new tweet or post on X (Twitter)",
        risk="reversible",
        permission="browser",
        run=compose,
        preview=lambda a: f"Compose tweet: \"{a.get('text', '')[:80]}\"?",
        params={"text": {"type": "string", "maxLength": 280}},
        required=("text",),
        examples=("tweet Hello World from ARES", "post on twitter launching my new project"),
    )

    api.tool(
        name="twitter_search",
        description="Search recent tweets and news on X (Twitter)",
        risk="read_only",
        permission="browser",
        run=search,
        preview=lambda a: f"Search X for '{a.get('query')}'?",
        params={"query": {"type": "string", "maxLength": 100}},
        required=("query",),
        examples=("search twitter for openai news", "find #python on twitter"),
    )

    api.tool(
        name="twitter_trends",
        description="View current trending topics on X (Twitter)",
        risk="read_only",
        permission="browser",
        run=trends,
        preview=lambda a: "Open trending topics on X?",
        params={},
        required=(),
        examples=("what is trending on twitter", "show twitter trends"),
    )

