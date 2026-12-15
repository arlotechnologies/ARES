"""YouTube connector: search, play videos, playlists or music directly on YouTube."""
from __future__ import annotations

import urllib.parse
import webbrowser

CONNECTOR = {
    "name": "youtube",
    "title": "YouTube",
    "description": "Search and play videos, tutorials, or music on YouTube.",
    "note": "Opens directly in your default browser without any login requirement.",
}


def register(api) -> None:
    def search_play(args, ctx):
        query = args.get("query", "").strip()
        if not query:
            webbrowser.open("https://www.youtube.com")
            return api.ok("Opened YouTube.")
        
        encoded = urllib.parse.quote(query)
        # Search query on YouTube
        url = f"https://www.youtube.com/results?search_query={encoded}"
        webbrowser.open(url)
        return api.ok(f"Opened YouTube search for '{query}'.")

    api.tool(
        name="youtube_play",
        description="Search and play a video or music on YouTube",
        risk="read_only",
        permission="browser",
        run=search_play,
        preview=lambda a: f"Search YouTube for '{a.get('query', '')}'?",
        params={"query": {"type": "string", "maxLength": 150}},
        required=("query",),
        examples=("play lofi beats on youtube", "search python tutorial on youtube", "youtube par song chalao"),
    )

