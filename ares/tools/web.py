"""Browser and media: open_url, web_search, play_youtube, play_music, look_up, web_answer.

- Well-known sites are opened by name ("open youtube"), never as a guessed address that might not exist.
- Searches remember where you are: right after opening YouTube, "search lo-fi" searches YouTube.
- "Play X on YouTube" opens the first matching video so it starts playing; "play X" uses Spotify.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
import webbrowser
from urllib.parse import quote, quote_plus, urlsplit

from ..registry import Registry, Result, Risk, Tool, ToolError

SITES = {   # spoken name -> address; only real, stable home pages
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "google drive": "https://drive.google.com", "drive": "https://drive.google.com", "google docs": "https://docs.google.com",
    "google maps": "https://www.google.com/maps", "maps": "https://www.google.com/maps", "github": "https://github.com",
    "facebook": "https://www.facebook.com", "instagram": "https://www.instagram.com", "twitter": "https://x.com",
    "x": "https://x.com", "linkedin": "https://www.linkedin.com", "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com", "wikipedia": "https://www.wikipedia.org",
    "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai", "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com", "spotify": "https://open.spotify.com", "reddit": "https://www.reddit.com",
    "stack overflow": "https://stackoverflow.com", "outlook": "https://outlook.live.com", "hotstar": "https://www.hotstar.com",
    "jiohotstar": "https://www.hotstar.com", "prime video": "https://www.primevideo.com", "zomato": "https://www.zomato.com",
    "swiggy": "https://www.swiggy.com", "canva": "https://www.canva.com", "figma": "https://www.figma.com",
    "notion": "https://www.notion.so", "discord": "https://discord.com/app", "telegram": "https://web.telegram.org",
}
SEARCH_IN = {   # where a follow-up "search X" goes, by the site last opened
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "maps": "https://www.google.com/maps/search/{q}",
    "amazon": "https://www.amazon.in/s?k={q}",
    "flipkart": "https://www.flipkart.com/search?q={q}",
    "github": "https://github.com/search?q={q}",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search={q}",
    "spotify": "https://open.spotify.com/search/{q}",
}
_TLDS = {"com", "org", "net", "in", "io", "dev", "ai", "co", "edu", "gov", "app", "me", "tv", "info", "uk", "us", "xyz"}
CONTEXT_SECONDS = 120


def site_key(name: str) -> str | None:
    key = name.strip().lower().removesuffix(".com").strip()
    return key if key in SITES else None


def remember_site(ctx, key: str | None) -> None:
    ctx.desk.last_site = (key, time.time()) if key else None


def current_site(ctx) -> str | None:
    last = getattr(ctx.desk, "last_site", None)
    return last[0] if last and time.time() - last[1] < CONTEXT_SECONDS else None


def clean_url(raw: str) -> str:
    raw = raw.strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.I):
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ToolError("I can only open http and https web addresses.")
    if "@" in parts.netloc:
        raise ToolError("That address looks unsafe, so I will not open it.")
    if "." not in parts.hostname or parts.hostname.rsplit(".", 1)[-1].lower() not in _TLDS | {"localhost"}:
        raise ToolError("That is not a website address.")
    return raw


def _open_url(args, ctx) -> Result:
    raw = args["url"].strip()
    key = site_key(raw)
    if key:                                               # "youtube", "gmail": the real home page, never a guess
        webbrowser.open(SITES[key])
        remember_site(ctx, key)
        return Result(True, f"Opening {raw.strip().title()}.")
    try:
        url = clean_url(raw)
    except ToolError:                                     # not an address: search for it instead of opening a dead page
        return _web_search({"query": raw}, ctx)
    webbrowser.open(url)
    host = urlsplit(url).hostname or ""
    remember_site(ctx, site_key(host.removeprefix("www.").rsplit(".", 1)[0]))
    return Result(True, f"Opening {host.removeprefix('www.')}.")


def _web_search(args, ctx) -> Result:
    query = args["query"].strip()
    where = args.get("site") or current_site(ctx)
    if where in SEARCH_IN:
        webbrowser.open(SEARCH_IN[where].replace("{q}", quote_plus(query)))
        remember_site(ctx, where)
        return Result(True, f"Searching {where.title()} for {query}.")
    webbrowser.open(ctx.cfg["search_url"].replace("{q}", quote_plus(query)))
    return Result(True, f"Searching the web for {query}.")


def first_video(html: str) -> str | None:
    match = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', html)
    return match.group(1) if match else None


def _play_youtube(args, ctx) -> Result:
    query = args["query"].strip()
    search = "https://www.youtube.com/results?search_query=" + quote_plus(query)
    try:
        request = urllib.request.Request(search, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
        with urllib.request.urlopen(request, timeout=8) as reply:
            video = first_video(reply.read(1_500_000).decode("utf-8", "replace"))
    except OSError:
        video = None
    remember_site(ctx, "youtube")
    if not video:                                         # shortcut: page format may change; then show the results
        webbrowser.open(search)
        return Result(True, f"I opened the YouTube results for {query}; please choose a video.")
    webbrowser.open(f"https://www.youtube.com/watch?v={video}")
    return Result(True, f"Playing {query} on YouTube.")


def _spotify_installed() -> bool:
    if shutil.which("spotify"):
        return True
    roaming = os.path.join(os.environ.get("APPDATA", ""), "Spotify", "Spotify.exe")
    packaged = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "Spotify.exe")
    return os.path.exists(roaming) or os.path.exists(packaged)


def _play_music(args, ctx) -> Result:
    query = args["query"].strip()
    remember_site(ctx, "spotify")
    if _spotify_installed():
        os.startfile("spotify:search:" + quote(query))
        return Result(True, f"Opening {query} in Spotify. Please press play to begin.")
    webbrowser.open("https://open.spotify.com/search/" + quote(query))
    return Result(True, f"Opening {query} in Spotify on the web. You may need to sign in.")


# ---------------------------------------------------------------- quick facts from Wikipedia
_WIKI = "https://en.wikipedia.org"
_ABBREV = re.compile(r"\b(?:Dr|Mr|Mrs|Ms|St|Jr|Sr|Prof|Mt|vs|etc|No|Inc|Ltd|Co|U\.S|e\.g|i\.e)\.$", re.I)


def _fetch(url: str) -> dict | list:
    request = urllib.request.Request(url, headers={"User-Agent": "ARES-assistant (open-source voice assistant)",
                                                   "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=8) as reply:
        return json.loads(reply.read().decode("utf-8"))


def summary_sentences(extract: str, count: int = 2) -> str:
    """The first sentences of a summary, not splitting after abbreviations such as "Dr." or initials."""
    out, current = [], ""
    for piece in re.split(r"(?<=[.!?])\s+", (extract or "").strip()):
        current = f"{current} {piece}".strip()
        if _ABBREV.search(current) or re.search(r"\b[A-Z]\.$", current):
            continue
        out.append(current)
        current = ""
        if len(out) == count:
            break
    if current and len(out) < count:
        out.append(current)
    return " ".join(out)


def _look_up(args, ctx) -> Result:
    query = re.sub(r"^(?:the|a|an)\s+", "", args["query"].strip(), flags=re.I) or args["query"].strip()
    try:
        found = _fetch(f"{_WIKI}/w/api.php?action=opensearch&limit=1&namespace=0&format=json&search=" + quote(query))
        titles = found[1] if isinstance(found, list) and len(found) > 1 else []
        if not titles:
            return Result(True, f"I couldn't find anything about {args['query'].strip()}.")
        page = _fetch(f"{_WIKI}/api/rest_v1/page/summary/" + quote(titles[0].replace(" ", "_"), safe=""))
    except OSError:
        raise ToolError("I couldn't reach Wikipedia. Check the internet connection.") from None
    if not isinstance(page, dict) or page.get("type") == "disambiguation" or not page.get("extract"):
        return Result(True, f"I couldn't find a clear answer about {args['query'].strip()}. Try saying it more fully.")
    return Result(True, summary_sentences(page["extract"]), data={"title": page.get("title"),
                                                                 "url": (page.get("content_urls") or {}).get("desktop", {}).get("page")})


# ---------------------------------------------------------------- live answers (Groq web search)
GROQ_CHAT = "https://api.groq.com/openai/v1/chat/completions"
WEB_MODEL = "openai/gpt-oss-120b"
_WEB_SYSTEM = ("You answer spoken questions about recent or live facts: news, scores, results, prices, releases, "
               "weather, schedules. Search the web, then answer in one or two short spoken sentences with the key "
               "fact first. Give dates for anything time-sensitive. No links, lists, markdown or citations. "
               "If the search finds nothing reliable, say so briefly.")
_CITE = re.compile(r"【[^】]*】|\[\d+(?:†[^\]]*)?\]")


def clean_web_answer(text: str) -> str:
    """Drop citation markers and markdown, and keep the answer short enough to say aloud."""
    t = _CITE.sub("", text or "")
    t = re.sub(r"\*\*|__|`|^#+\s*|^\s*[-*•]\s+", "", t, flags=re.M)
    t = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s+", " ", t)).strip()
    sentences = re.split(r"(?<=[.!?])\s+", t)
    out = ""
    for s in sentences:
        if out and len(out) + len(s) > 320:
            break
        out = f"{out} {s}".strip()
    return out


def _groq_post(body: dict, key: str, timeout: float = 25) -> dict:
    request = urllib.request.Request(GROQ_CHAT, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "ARES",
                                              "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.loads(reply.read().decode("utf-8"))


WEB_TRANSPORT = _groq_post     # replaced in tests


def _web_answer(args, ctx) -> Result:
    from .. import providers
    question = args["question"].strip()
    key = providers.load_key("groq")
    if not key:
        raise ToolError("Live answers need a Groq key. Add one in Intelligence, then ask again.")
    now = time.strftime("%A %d %B %Y")
    body = {"model": WEB_MODEL, "temperature": 0.2, "max_completion_tokens": 700,
            "tools": [{"type": "browser_search"}], "tool_choice": "auto",
            "messages": [{"role": "system", "content": _WEB_SYSTEM},
                         {"role": "user", "content": f"Today is {now}. {question}"}]}
    try:
        data = WEB_TRANSPORT(body, key)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise ToolError("Groq did not accept the key. Update it in Intelligence.") from None
        if error.code == 429:
            raise ToolError("Groq is busy right now. Try again in a minute.") from None
        raise ToolError("The live search didn't work just now.") from None
    except (OSError, ValueError):
        raise ToolError("I couldn't reach the internet for a live answer.") from None
    message = ((data.get("choices") or [{}])[0].get("message") or {})
    answer = clean_web_answer(message.get("content") or "")
    if not answer:
        raise ToolError("I couldn't find a clear answer to that.")
    return Result(True, answer, data={"question": question})


def register(registry: Registry) -> None:
    text = {"type": "string", "maxLength": 300}
    registry.register(Tool(
        name="open_url", description="Open a website by name (youtube, gmail) or by address",
        risk=Risk.READ_ONLY, permission="browser", run=_open_url,
        preview=lambda a: f"Open {a['url']}?",
        params={"url": {"type": "string", "maxLength": 500}}, required=("url",),
        examples=("Go to youtube.com", "open wikipedia.org", "open youtube")))
    registry.register(Tool(
        name="web_search", description="Search the web, or YouTube, Maps, Amazon and others with site",
        risk=Risk.READ_ONLY, permission="browser", run=_web_search,
        preview=lambda a: f"Search for {a['query']}?",
        params={"query": text, "site": {"type": "string", "enum": sorted(SEARCH_IN)}}, required=("query",),
        examples=("Search for laptops", "google best pizza near me", "laptops search karo")))
    registry.register(Tool(
        name="play_youtube", description="Play a song or video on YouTube (opens the first matching video)",
        risk=Risk.READ_ONLY, permission="browser", run=_play_youtube,
        preview=lambda a: f"Play {a['query']} on YouTube?",
        params={"query": text}, required=("query",),
        examples=("play believer on youtube", "open youtube and play shape of you", "youtube pe kesariya chalao")))
    registry.register(Tool(
        name="play_music", description="Play a song, artist or playlist (Spotify)",
        risk=Risk.READ_ONLY, permission="browser", run=_play_music,
        preview=lambda a: f"Play {a['query']} in Spotify?",
        params={"query": text}, required=("query",),
        examples=("play believer", "play some arijit singh", "kesariya play cheyyi")))
    registry.register(Tool(
        name="look_up", description="Answer a factual question about a person, place or thing from Wikipedia",
        risk=Risk.READ_ONLY, permission="browser", run=_look_up,
        preview=lambda a: f"Look up {a['query']}?",
        params={"query": {"type": "string", "maxLength": 120}}, required=("query",),
        examples=("who is sundar pichai", "tell me about the taj mahal", "who was abdul kalam")))
    registry.register(Tool(
        name="web_answer", description="Answer a question about recent or live facts (news, scores, prices, results) by searching the web",
        risk=Risk.READ_ONLY, permission="browser", run=_web_answer,
        preview=lambda a: f"Search the web for: {a['question']}?",
        params={"question": {"type": "string", "maxLength": 300}}, required=("question",),
        examples=("who won the match yesterday", "what's the price of gold today", "latest on the iphone launch")))
