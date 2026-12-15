"""Headlines from Google News' public RSS feeds: free, no account. Titles are read aloud as text only."""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

CONNECTOR = {
    "name": "news",
    "title": "News",
    "description": "Top headlines, or the latest on any topic.",
    "note": "Reads public Google News feeds. Headlines are only read out, never acted on.",
}


def headlines(xml_text: str, limit: int = 5) -> list[str]:
    root = ET.fromstring(xml_text)
    titles = []
    for item in root.iter("item"):
        title = html.unescape(item.findtext("title") or "").strip()
        title = re.sub(r"\s+-\s+[^-]+$", "", title)          # drop " - Publisher"
        if title:
            titles.append(title)
        if len(titles) == limit:
            break
    return titles


def top(topic: str = "", country: str = "IN", limit: int = 5) -> list[str]:
    """Headline titles, newest first. Raises OSError or ET.ParseError when the feed can't be read."""
    country = (country or "IN").upper()[:2]
    tail = f"hl=en-{country}&gl={country}&ceid={country}:en"
    url = (f"https://news.google.com/rss/search?q={urllib.parse.quote(topic)}&{tail}" if topic
           else f"https://news.google.com/rss?{tail}")
    request = urllib.request.Request(url, headers={"User-Agent": "ARES-assistant"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return headlines(reply.read().decode("utf-8", "replace"), limit)


def register(api) -> None:
    def run(args, ctx):
        topic = (args.get("topic") or "").strip()
        try:
            titles = top(topic, args.get("country") or "IN")
        except (OSError, ET.ParseError):
            raise api.fail("I couldn't reach the news feed. Check the internet connection.") from None
        if not titles:
            return api.ok("I found no headlines for that.", data=[])
        intro = f"Latest on {topic}: " if topic else "Top headlines: "
        return api.ok(intro + " ... ".join(titles), data=titles)

    api.tool(name="news_headlines", description="Read the top headlines, or the latest headlines about a topic",
             risk="read_only", permission="browser", run=run,
             preview=lambda a: f"Read headlines{' about ' + a['topic'] if a.get('topic') else ''}?",
             params={"topic": {"type": "string", "maxLength": 80}, "country": {"type": "string", "maxLength": 2}},
             examples=("what's in the news", "latest news about cricket", "aaj ki khabar"))
