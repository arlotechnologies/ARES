"""Fast path: turn a sentence into a tool call with rules, no language model.

Rules cover English, Hindi and Telugu (romanised and native script), including
verb-final word order such as "chrome kholo". The Hindi and Telugu phrases were
written without a native-speaker review.
"""
from __future__ import annotations

import difflib
import functools
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from .safety import NEVER_BY_COMMAND
from .textutil import WAKE_NAMES, NUM, find_number, fold, normalize, parse_when, to_int


@dataclass
class Route:
    tool: str
    args: dict = field(default_factory=dict)
    source: str = "rule"      # "rule" | "learned" | "llm"


SELECTED = "@selected"   # the file selected in File Explorer
LAST = "@last"           # the file ARES last touched

_THIS_FILE = re.compile(fold(
    r"^(?:(?:this|that|the|selected|ye|yeh|is|iss|ee|यह|ये|इस|ఈ)\s+)?"
    r"(?:file|document|doc|फ़ाइल|फाइल|ఫైల్)$|^(?:this|that|isko|ise|इसे|इसको|dinni|deenni|దీన్ని)$"), re.I)
_IT = re.compile(fold(r"^(?:it|usko|use|उसे|daanni|దాన్ని)$"), re.I)

_TLDS = {"com", "org", "net", "in", "io", "dev", "ai", "co", "edu", "gov", "app", "me", "tv",
         "info", "uk", "us", "xyz"}
_FOLDERS = r"downloads?|documents?|desktop|pictures?|music|videos?"

# Native-script names for a few apps and folders, mapped to what the tools expect.
TRANSLIT = {
    "क्रोम": "chrome", "नोटपैड": "notepad", "कैलकुलेटर": "calculator", "सेटिंग्स": "settings",
    "క్రోమ్": "chrome", "నోట్‌ప్యాడ్": "notepad", "నోట్ప్యాడ్": "notepad", "కాలిక్యులేటర్": "calculator",
    "సెట్టింగ్స్": "settings",
    "डाउनलोड": "downloads", "डाउनलोड्स": "downloads", "डॉक्यूमेंट्स": "documents", "डेस्कटॉप": "desktop",
    "డౌన్‌లోడ్స్": "downloads", "డౌన్లోడ్స్": "downloads", "డాక్యుమెంట్స్": "documents", "డెస్క్‌టాప్": "desktop",
}
TRANSLIT = {fold(key): value for key, value in TRANSLIT.items()}

_OPEN = (r"open|launch|start|run")
_OPEN_END = (r"kholo|khol do|khol dijiye|chalu karo|open karo|open kar do|खोलो|खोल दो|ओपन करो|"
             r"teruvu|tervu|open cheyyi|open chey|open cheyi|తెరువు|తెరవండి|ఓపెన్ చేయి|ఓపెన్ చెయ్యి")
_SHOW_END = _OPEN_END + r"|dikhao|दिखाओ|chupinchu|చూపించు"
_DELETE_END = (r"delete karo|delete kar do|hatao|hata do|mita do|डिलीट करो|हटाओ|हटा दो|"
               r"delete cheyyi|delete chey|teesey|tolaginchu|తొలగించు|డిలీట్ చేయి")
_DO_END = r"karo|kar do|करो|कर दो|cheyyi|chey|pettu|ki pettu|చేయి|పెట్టు|కి పెట్టు"

_VOLUME = r"volume|sound|awaaz|aawaz|awaz|आवाज़|आवाज|वॉल्यूम|వాల్యూమ్|శబ్దం"
_BRIGHT = r"brightness|roshni|ब्राइटनेस|रोशनी|బ్రైట్‌నెస్|బ్రైట్నెస్|వెలుతురు"
_UP = r"up|increase|raise|louder|higher|brighter|badhao|बढ़ाओ|penchu|పెంచు"
_DOWN = r"down|decrease|lower|quieter|dimmer|reduce|kam karo|ghatao|कम करो|घटाओ|tagginchu|తగ్గించు"


@functools.lru_cache(maxsize=None)
def _rx(pattern: str):
    return re.compile(fold(pattern), re.I)


def _m(pattern: str, text: str):
    return _rx(pattern).match(text)


def _s(pattern: str, text: str):
    return _rx(pattern).search(text)


def _file_ref(text: str) -> str:
    text = text.strip()
    if _THIS_FILE.match(text):
        return SELECTED
    if _IT.match(text):
        return LAST
    text = re.sub(r"^(?:the\s+)?(?:file|document)\s+(?:called\s+|named\s+)?", "", text, flags=re.I)
    return text.strip()


def _name(text: str) -> str:
    text = text.strip()
    return TRANSLIT.get(text, text)


def _is_domain(text: str) -> bool:
    match = re.match(r"^(?:https?://)?([\w-]+(?:\.[\w-]+)+)(?:[/:?#]\S*)?$", text, re.I)
    return bool(match) and match.group(1).rsplit(".", 1)[-1].lower() in _TLDS


def _level(text: str, word_re: str):
    """Shared by volume and brightness: 'volume to 30', 'volume up', 'awaaz 30 karo'."""
    if not _s(rf"(?<!\S)(?:{word_re})(?!\S)", text):
        return None
    number = find_number(text)
    up = _s(rf"(?<!\S)(?:{_UP})(?!\S)", text)
    down = _s(rf"(?<!\S)(?:{_DOWN})(?!\S)", text)
    if number is not None:
        relative = (up or down) and not _s(r"(?<!\S)(?:to|ko|ki|కి|को)(?!\S)", text)
        if relative:
            return {"delta": min(number, 100) * (1 if up else -1)}
        if 200 <= number <= 2100 and str(number)[0] == "2" and int(str(number)[1:]) <= 100:
            number = int(str(number)[1:])       # speech models write "to thirty" as "230"
        return {"level": number} if 0 <= number <= 100 else None
    if up:
        return {"delta": 10}
    if down:
        return {"delta": -10}
    if _s(r"(?<!\S)(?:max|maximum|full)(?!\S)", text):
        return {"level": 100}
    return None


Rule = Callable[[str], Route | None]
_RULES: list[Rule] = []


def rule(fn: Rule) -> Rule:
    _RULES.append(fn)
    return fn


@rule
def _quit_ares(t):
    if _m(rf"^(?:quit|exit|close|shut down|shutdown)(?:\s+(?:(?:the|this)\s+)?{WAKE_NAMES}(?:\s+app)?|\s+(?:the|this)\s+(?:app|assistant))?$", t):
        return Route("quit_ares")


_HELLO = r"hi|hello|hey|hey there|hiya|yo|namaste|namaskar|namaskaram|నమస్కారం|नमस्ते"
_THANKS = r"thanks|thank you|thank you so much|thanks a lot|thx|ty|ok thanks|okay thanks|great thanks|shukriya|dhanyavaad|dhanyavad|धन्यवाद|శుక్రియా|ధన్యవాదాలు"


@rule
def _personal(t):
    """Small talk, the briefing, and what ARES remembers about you: answered at once, with no model."""
    wake = rf"(?:\s+{WAKE_NAMES})?"
    if _m(rf"^(?:{_HELLO}){wake}$", t):
        return Route("small_talk", {"kind": "greeting"})
    if _m(rf"^(?:{_THANKS}){wake}$", t):
        return Route("small_talk", {"kind": "thanks"})
    if _m(rf"^(?:how are you(?: doing| today)?|how's it going|how are things|what's up|kaise ho|ela unnav|ela unnavu){wake}$", t):
        return Route("small_talk", {"kind": "how"})
    if _m(r"^(?:who are you|what are you|what's your name|what is your name|introduce yourself|tell me about yourself)$", t):
        return Route("small_talk", {"kind": "who"})
    if _m(rf"^good ?night{wake}$", t):
        return Route("small_talk", {"kind": "night"})
    if _m(rf"^(?:bye|goodbye|bye bye|see you|see you later|see ya){wake}$", t):
        return Route("small_talk", {"kind": "bye"})
    if _m(rf"^(?:(?:good )?morning{wake}|brief me|(?:give me )?(?:my|the|a) (?:morning |daily )?briefing|"
          r"what's my day like|what is my day like|how does my day look|how's my day looking)$", t):
        return Route("briefing", {})
    m = _m(r"^(?:my (?:home )?city is|i live in|set my (?:home )?city to|change my city to)\s+([a-z][a-z .'-]{1,59})$", t)
    if m:
        return Route("set_home_city", {"city": m.group(1)})
    if _m(r"^(?:what do you (?:know|remember) about me|what do you remember|what have you remembered|"
          r"what (?:things )?do you know about me)$", t):
        return Route("recall_facts", {})
    m = _m(r"^(?:remember|keep in mind)(?:\s+that)?\s+(?!to\b|me\b|this$|that$|it$)(.{3,200})$", t)
    if m:
        return Route("remember_fact", {"text": m.group(1)})
    m = _m(r"^forget\s+(?:that\s+|about\s+)?(?!it$|this$|that$|everything$)(.{2,120})$", t)
    if m:
        return Route("forget_fact", {"text": m.group(1)})


_PLAY = r"play|chalao|chala do|bajao|play karo|play cheyyi|play chey|చలావో|प्ले करो|चलाओ|బజావో"


@rule
def _play(t):
    yt = r"(?:on |in )?youtube(?: pe| par| lo| mein)?"
    m = (_m(rf"^(?:open |go to )?youtube(?: and)? (?:{_PLAY}) (.+)$", t)
         or _m(rf"^(?:play|put on) (.+?) {yt}$", t)
         or _m(rf"^youtube (?:pe |par |lo |mein )?(.+?) (?:{_PLAY})$", t)
         or _m(rf"^(.+?) {yt} (?:{_PLAY})$", t))
    if m:
        return Route("play_youtube", {"query": m.group(1).strip()})
    m = (_m(r"^(?:play|put on|start playing)(?: the song| some)? (.+?)(?: on spotify| in spotify)?$", t)
         or _m(rf"^(.+?) (?:{_PLAY})$", t))
    if m and m.group(1).lower() not in ("music", "it", "the music", "song", "a song"):
        return Route("play_music", {"query": m.group(1).strip()})


@rule
def _search_in(t):
    sites = "youtube|maps|google maps|amazon|flipkart|github|wikipedia|spotify"
    m = (_m(rf"^(?:in|on) ({sites}),? search(?: for)? (.+)$", t)
         or _m(rf"^search(?: for)? (.+?) (?:in|on) ({sites})$", t))
    if m:
        a, b = m.group(1).lower(), m.group(2)
        site, query = (a, b) if a in sites.split("|") else (b.lower(), a)
        return Route("web_search", {"query": query.strip(), "site": "maps" if "maps" in site else site})


@rule
def _everyday(t):
    """Everyday connector actions answered instantly. Each only fires if its connector is switched on."""
    # media keys work with any player
    if _m(r"^(?:pause|stop|resume|unpause)(?: the)? (?:music|song|video|playback|it)$|^(?:pause|resume)$|^gaana (?:roko|chalao)$", t):
        return Route("media_control", {"action": "play_pause"})
    if _m(r"^(?:next|skip)(?: the)?(?: song| track| video)?$|^play the next (?:song|track)$|^agla gaana$", t):
        return Route("media_control", {"action": "next"})
    if _m(r"^(?:previous|go back to the previous|last)(?: song| track)$|^play the previous (?:song|track)$", t):
        return Route("media_control", {"action": "previous"})
    # maths and units
    m = _m(r"^(?:what(?:'s| is)|calculate|compute|how much is)\s+([0-9(][0-9+\-*/×x÷%.^() a-z]*[0-9)])\??$", t)
    if m and re.search(r"[0-9]", m.group(1)) and re.search(r"[+\-*/×x÷%^]|sqrt|sin|cos|tan|log", m.group(1)):
        return Route("calculate", {"expression": m.group(1).replace("×", "*").replace(" x ", " * ").replace("÷", "/")})
    m = _m(r"^(?:convert\s+)?(\d+(?:\.\d+)?)\s*([a-z°]+)\s+(?:to|in|into)\s+([a-z°]+)$", t)
    if m:
        return Route("convert_unit", {"value": float(m.group(1)), "from_unit": m.group(2), "to_unit": m.group(3)})
    # knowledge from the web, read aloud
    m = _m(r"^(?:what(?:'s| is) the )?weather(?: like)?(?: today| now)? in ([a-z .'-]+)\??$|^how(?:'s| is) the weather in ([a-z .'-]+)\??$|^([a-z .'-]+) ka mausam$", t)
    if m:
        return Route("weather_now", {"place": next(g for g in m.groups() if g).strip()})
    m = _m(r"^(?:what does|what's the meaning of|meaning of|define)\s+([a-z'-]+)(?:\s+mean)?\??$", t)
    if m:
        return Route("define_word", {"word": m.group(1)})
    m = _m(r"^(?:(?:what's|what is) in the news|(?:read me |tell me )?(?:the )?(?:latest |top )?(?:news|headlines))(?: about| on)?(?: (.+?))?\??$", t)
    if m:
        return Route("news_headlines", {"topic": m.group(1)} if m.group(1) else {})
    m = _m(r"^(?:who (?:won|is winning|will win|scored)\b|what(?:'s| is) the (?:score|scores|result|results|latest)\b|"
           r"(?:latest|any updates?|updates?) (?:on|about)\b|what happened (?:in|at|to|with|today|yesterday)\b|"
           r"(?:what(?:'s| is) )?(?:the )?(?:current |today's |live )?(?:stock |share )?price of\b|when is the next\b|"
           r"(?:is|are) there (?:a |any )?.+ (?:today|tonight|this week)$)", t)
    if m:
        return Route("web_answer", {"question": t})
    m = _m(r"^(?:who (?:is|was|were|are)|tell me about|who's)\s+(?!(?:my|your|you|me|i|it|this|that|there|here)\b)"
           r"(?!the (?:time|weather|news|date|day)\b)(.{2,80}?)\??$", t)
    if m and not re.search(r"\b(?:calling|playing|online|speaking|on the phone)$", m.group(1)):
        return Route("look_up", {"query": m.group(1).strip()})
    m = _m(r"^translate (.+?) (?:into|to|in) ([a-z]+)$", t)
    if m:
        return Route("translate_text", {"text": m.group(1), "language": m.group(2)})
    # your accounts
    if _m(r"^(?:any |do i have any |check (?:my )?|read (?:me )?my )?(?:new |unread )?(?:e-?mails?|mail)(?: for me)?\??$|^check my (?:inbox|mail)$", t):
        return Route("email_unread", {})
    if _m(r"^(?:any |check (?:my )?)?github(?: notifications)?\??$|^any github notifications\??$", t):
        return Route("github_notifications", {})
    # this laptop
    m = _m(r"^turn (on|off) (?:the )?(wi-?fi|bluetooth)$|^turn (?:the )?(wi-?fi|bluetooth) (on|off)$", t)
    if m:
        state = m.group(1) or m.group(4)
        radio = (m.group(2) or m.group(3)).replace("-", "").replace("wifi", "wifi")
        return Route("radio_switch", {"radio": "wifi" if "wi" in radio else "bluetooth", "on": state == "on"})
    if _m(r"^(?:lock (?:the |my )?(?:screen|laptop|computer|pc)|lock it)$", t):
        return Route("power_lock", {})
    m = _m(r"^switch (?:back )?to (?:my |the )?(.+?)(?: window)?$", t)
    if m and len(m.group(1).split()) <= 3 and m.group(1).lower() not in ("dark mode", "light mode", "dark", "light"):
        return Route("window_switch", {"app": m.group(1)})
    m = _m(r"^open (?:the )?(.+?) settings$", t)
    if m:
        return Route("settings_open", {"page": m.group(1)})
    if _m(r"^(?:how much )?battery(?: left| level| status)?\??$|^how much battery (?:is left|do i have)\??$", t):
        return Route("battery_status", {})


@rule
def _install_app(t):
    m = _m(r"^(?:install|download and install|get me)(?: the)? (.+?)(?: app)?$", t)
    if m and len(m.group(1)) <= 60:
        return Route("install_app", {"app": m.group(1).strip()})


@rule
def _clock(t):
    if _m(r"^(?:what(?:'s| is)? the time|what time is it|what's the time|time|current time|tell me the time|"
          r"time kya hai|time kya hua|samay kya hai|kitne baje hain|कितने बजे हैं|समय क्या है|टाइम क्या है|"
          r"time entha|time enta|time entha ayyindi|టైం ఎంత|టైమ్ ఎంత|సమయం ఎంత)"
          r"(?:\s+(?:now|right now|abhi|अभी|ippudu|ఇప్పుడు))?$", t):
        return Route("clock")


@rule
def _calendar_read(t):
    m = _m(r"^(?:what(?:'s| is) on my calendar|what do i have|show (?:me )?my calendar|my calendar|"
           r"any meetings?|do i have (?:any )?meetings?|calendar)(?:\s+(?:for|on))?\s*(today|tomorrow)?$", t)
    if m:
        return Route("calendar_read", {"day": (m.group(1) or "today").lower()})
    if _m(r"^(?:aaj ka calendar|aaj kya hai calendar mein|आज का कैलेंडर|ee roju calendar|ఈ రోజు క్యాలెండర్)"
          r"(?:\s+(?:dikhao|दिखाओ|chupinchu|చూపించు))?$", t):
        return Route("calendar_read", {"day": "today"})
    if _m(r"^(?:kal ka calendar|कल का कैलेंडर|repu calendar|రేపు క్యాలెండర్)"
          r"(?:\s+(?:dikhao|दिखाओ|chupinchu|చూపించు))?$", t):
        return Route("calendar_read", {"day": "tomorrow"})


_DESKTOP = (r"^(?:minimi[sz]e\s+(?:everything|all|all (?:the )?windows|every window)|show (?:me )?(?:the |my )?desktop|"
            r"sab minimi[sz]e karo|sab kuch minimi[sz]e karo|anni minimi[sz]e cheyyi|सब मिनिमाइज़ करो|అన్నీ మినిమైజ్ చేయి)$")


@rule
def _open_folder(t):
    if _m(_DESKTOP, t):
        return None             # "show desktop" means minimise the windows, not open the Desktop folder
    m = _m(rf"^(?:show|open|go to)\s+(?:me\s+)?(?:my\s+|the\s+)?({_FOLDERS})(?:\s+folder)?$", t)
    if not m:
        m = _m(rf"^(?:mera\s+|mere\s+|naa\s+|my\s+)?({_FOLDERS})(?:\s+folder)?\s+(?:{_SHOW_END})$", t)
    if m:
        return Route("open_folder", {"folder": m.group(1).lower()})
    m = _m(rf"^(\S+)(?:\s+(?:folder|फ़ोल्डर|फोल्डर|ఫోల్డర్))?\s+(?:{_SHOW_END})$", t)
    if m and TRANSLIT.get(m.group(1)) in ("downloads", "documents", "desktop"):
        return Route("open_folder", {"folder": TRANSLIT[m.group(1)]})


@rule
def _open_url(t):
    from .tools.web import site_key
    m = _m(r"^(?:go to|open|visit|browse to|take me to)\s+(?:the\s+)?(.+?)(?:\s+website|\s+site)?$", t)         or _m(rf"^(.+?)\s+(?:{_OPEN_END})$", t)
    if m and (_is_domain(m.group(1)) or site_key(m.group(1)) and not _installed_app(m.group(1))):
        return Route("open_url", {"url": m.group(1)})


@rule
def _web_search(t):
    m = _m(r"^(?:search(?:\s+(?:the web|online|google|the internet))?(?:\s+for)?|google|look up|web search(?:\s+for)?)\s+(.+)$", t)
    if not m:
        m = _m(r"^(.+?)\s+(?:search karo|search kar do|dhundo|khojo|खोजो|सर्च करो|ढूंढो|"
               r"search cheyyi|search chey|vethuku|వెతుకు|సెర్చ్ చేయి)$", t)
    if m:
        return Route("web_search", {"query": m.group(1).strip()})


@rule
def _mute(t):
    if _m(r"^(?:unmute|unmute (?:the )?(?:sound|volume|audio)|awaaz chalu karo|unmute karo|unmute cheyyi|"
          r"अनम्यूट करो|అన్‌మ్యూట్ చేయి)$", t):
        return Route("mute", {"on": False})
    if _m(r"^(?:mute|mute (?:the )?(?:sound|volume|audio|it)|silence|awaaz band karo|mute karo|mute kar do|"
          r"mute cheyyi|mute chey|म्यूट करो|आवाज़ बंद करो|आवाज बंद करो|మ్యూట్ చేయి)$", t):
        return Route("mute", {"on": True})


@rule
def _volume(t):
    args = _level(t, _VOLUME)
    if args:
        return Route("set_volume", args)


@rule
def _brightness(t):
    args = _level(t, _BRIGHT)
    if args:
        return Route("set_brightness", args)
    if _s(r"(?<!\S)(?:screen|display)(?!\S)", t):
        if _s(r"(?<!\S)brighter(?!\S)", t):
            return Route("set_brightness", {"delta": 10})
        if _s(r"(?<!\S)(?:dimmer|darker)(?!\S)", t):
            return Route("set_brightness", {"delta": -10})


@rule
def _theme(t):
    m = _s(r"(?<!\S)(dark|light|डार्क|लाइट|డార్క్|లైట్)\s+(?:mode|theme|मोड|మోడ్)(?!\S)", t)
    if m:
        word = m.group(1).lower()
        return Route("set_theme", {"mode": "dark" if word in ("dark", "डार्क", "డార్క్") else "light"})


@rule
def _font(t):
    if _s(r"(?:font|text)\s+size|(?:bigger|larger|smaller)\s+(?:text|font)|"
                 r"make (?:the )?(?:text|font) (?:bigger|larger|smaller)|font bada karo|फ़ॉन्ट|ఫాంట్", t):
        return Route("set_font_size")


@rule
def _create_folder(t):
    m = _m(rf"^(?:create|make|add|new)\s+(?:a\s+)?(?:new\s+)?folder\s+(?:called\s+|named\s+)?(.+?)"
           rf"(?:\s+in\s+(?:my\s+|the\s+)?({_FOLDERS})(?:\s+folder)?)?$", t)
    if not m:
        m = _m(r"^(.+?)\s+(?:naam ka|nam ka|naam se|ane|नाम का|నామ్ కా|అనే)\s+(?:ek\s+|oka\s+)?(?:folder|फ़ोल्डर|फोल्डर|ఫోల్డర్)\s+"
               r"(?:banao|bana do|create karo|बनाओ|create cheyyi|create chey|చేయి|సృష్టించు|క్రియేట్ చేయి)()$", t)
    if m:
        args = {"name": m.group(1).strip()}
        if m.group(2):
            args["parent"] = m.group(2).lower()
        return Route("create_folder", args)


@rule
def _create_note(t):
    m = _m(r"^(?:create|make|write|take|add|new)\s+(?:a\s+)?(?:new\s+)?note"
           r"(?:\s+(?:called|named|titled)\s+(.+?))?(?:\s+(?:saying|that says|with text|:)\s+(.+))?$", t)
    if m:
        args = {}
        if m.group(1):
            args["name"] = m.group(1).strip()
        if m.group(2):
            args["text"] = m.group(2).strip()
        return Route("create_file", args)
    m = _m(r"^(?:ek\s+|oka\s+)?note\s+(?:banao|likho|बनाओ|लिखो|raayi|create cheyyi|రాయి)$", t)
    if m:
        return Route("create_file", {})


@rule
def _build(t):
    m = _m(r"^(?:build|make|create|generate)\s+(?:me\s+)?(?:a|an)\s+(.+?)\s*(?:web\s*app|website|web\s*page|app|project|site)$", t)
    if not m:
        m = _m(r"^(?:ek\s+|oka\s+)?(.+?)\s+(?:web\s*app|website|app)\s+(?:banao|bana do|बनाओ|create cheyyi|"
               r"build cheyyi|tayaru cheyyi|తయారు చేయి)$", t)
    if m:
        return Route("build_project", {"description": m.group(1).strip() + " web app"})


@rule
def _move(t):
    m = _m(r"^move\s+(.+?)\s+(?:to|into)\s+(?:the\s+|my\s+)?(.+?)(?:\s+folder)?$", t)
    if not m:
        m = _m(r"^(.+?)\s+(?:ko\s+)?(\S+)\s+(?:mein|me|में|lo|loki|లో|లోకి)\s+(?:daalo|dalo|move karo|rakho|डालो|रखो|"
               r"move cheyyi|pettu|పెట్టు|మూవ్ చేయి)$", t)
    if m:
        return Route("move_file", {"path": _file_ref(m.group(1)), "dest": _name(m.group(2))})


@rule
def _rename(t):
    m = _m(r"^rename\s+(.+?)\s+(?:to|as)\s+(.+)$", t)
    if not m:
        m = _m(r"^(.+?)\s+(?:ka naam|का नाम|peru|పేరు)\s+(.+?)\s+(?:rakho|karo|kar do|रखो|करो|pettu|ga marchu|పెట్టు|గా మార్చు)$", t)
    if m:
        return Route("rename_file", {"path": _file_ref(m.group(1)), "new_name": m.group(2).strip()})


@rule
def _spotify(t):
    if re.search(r"^(?:pause|stop)\s+(?:the\s+)?(?:music|song|spotify)$", t, re.I):
        return Route("spotify_pause", {})
    if re.search(r"^(?:next|skip)\s+(?:the\s+)?(?:song|track)(?:\s+on\s+spotify)?$", t, re.I):
        return Route("spotify_next", {})
    m = _m(r"^play\s+(.+?)\s+on\s+spotify$", t) or _m(r"^spotify\s+(?:pe|par)\s+(.+?)\s+(?:chalao|bajao)$", t)
    if m:
        return Route("spotify_play", {"query": m.group(1).strip()})


@rule
def _youtube(t):
    m = _m(r"^play\s+(.+?)\s+on\s+youtube$", t) or _m(r"^search\s+(.+?)\s+on\s+youtube$", t) or _m(r"^youtube\s+(?:pe|par)\s+(.+?)\s+(?:chalao|dekho|search karo)$", t)
    if m:
        return Route("youtube_play", {"query": m.group(1).strip()})


@rule
def _maps(t):
    m = _m(r"^(?:directions?|how to get)\s+to\s+(.+?)(?:\s+from\s+(.+?))?(?:\s+on\s+maps)?$", t)
    if m:
        dest, orig = m.group(1).strip(), (m.group(2).strip() if m.group(2) else "")
        return Route("maps_directions", {"destination": dest, "origin": orig})
    m = _m(r"^(?:show|find|search)\s+(.+?)\s+on\s+maps?$", t) or _m(r"^maps?\s+(?:pe|par)\s+(.+?)\s+(?:dikhao|dhoondo)$", t)
    if m:
        return Route("maps_search", {"query": m.group(1).strip()})


@rule
def _github(t):
    m = _m(r"^(?:open|show)\s+(?:github\s+repo\s+|repo\s+)?([a-zA-Z0-9_\-\.]+\/[a-zA-Z0-9_\-\.]+)(?:\s+on\s+github)?$", t)
    if m:
        return Route("github_repo", {"repo": m.group(1).strip()})
    m = _m(r"^search\s+github\s+for\s+(.+)$", t) or _m(r"^find\s+(.+?)\s+on\s+github$", t)
    if m:
        return Route("github_search", {"query": m.group(1).strip()})


@rule
def _gmail(t):
    m = _m(r"^(?:draft|compose|send)\s+(?:an?\s+)?email\s+to\s+(\S+@\S+)(?:\s+with\s+subject\s+(.+?))?(?:\s+saying\s+(.+))?$", t)
    if m:
        return Route("gmail_compose", {
            "to": m.group(1).strip(),
            "subject": (m.group(2) or "").strip(),
            "body": (m.group(3) or "").strip(),
            "client": "gmail",
        })


@rule
def _meet(t):
    if re.search(r"^(?:start|create|new)\s+(?:a\s+)?(?:google\s+)?meet(?:\s+call|\s+meeting)?$", t, re.I):
        return Route("meet_start", {})
    m = _m(r"^join\s+(?:google\s+)?meet\s+([a-z0-9\-]+)$", t)
    if m:
        return Route("meet_join", {"code": m.group(1).strip()})


@rule
def _notes(t):
    m = _m(r"^(?:take|save|add)\s+(?:a\s+)?note\s*:\s*(.+)$", t) or _m(r"^(?:take|save|add)\s+(?:a\s+)?note\s+(.+)$", t)
    if m:
        return Route("notes_add", {"text": m.group(1).strip()})
    if re.search(r"^(?:show|list|read)\s+(?:my\s+)?notes$", t, re.I):
        return Route("notes_list", {})


@rule
def _twitter(t):
    m = _m(r"^(?:tweet|post on twitter|post on x)\s*:\s*(.+)$", t) or _m(r"^(?:tweet|post on twitter|post on x)\s+(.+)$", t)
    if m:
        return Route("twitter_compose", {"text": m.group(1).strip()})
    if re.search(r"^(?:what is trending on twitter|show twitter trends|twitter trends)$", t, re.I):
        return Route("twitter_trends", {})


@rule
def _calculator(t):
    m = _m(r"^(?:calculate|what is|compute)\s+([\d\.\s\+\-\*\/\(\)\^\%]+)$", t)
    if m and re.search(r"[\+\-\*\/]", m.group(1)):
        return Route("calculate", {"expression": m.group(1).strip()})


@rule
def _sysinfo(t):
    if re.search(r"^(?:battery status|battery percentage|check battery|how much battery)$", t, re.I):
        return Route("battery_status", {})
    if re.search(r"^(?:system info|system specifications|specs of this laptop|laptop specs)$", t, re.I):
        return Route("system_info", {})


@rule
def _clipboard(t):
    if re.search(r"^(?:read clipboard|what is in clipboard|clipboard content)$", t, re.I):
        return Route("clipboard_read", {})
    m = _m(r"^copy\s+(.+?)\s+to\s+clipboard$", t)
    if m:
        return Route("clipboard_copy", {"text": m.group(1).strip()})


@rule
def _whatsapp(t):
    m = _m(r"^(?:send\s+(?:a\s+)?)?whatsapp\s+(?:to\s+)?(\+?\d[\d\s-]{6,16}\d)\s+(?:saying|message|msg)\s+(.+)$", t)
    if not m:
        m = _m(r"^(?:send\s+(?:a\s+)?)?whatsapp\s+(?:message\s+)?(?:to\s+)?(\+?\d[\d\s-]{6,16}\d)\s*:\s*(.+)$", t)
    if m:
        return Route("whatsapp_message", {"phone": m.group(1).replace(" ", "").replace("-", ""), "text": m.group(2).strip()})


@rule
def _sheet_add_row(t):
    m = _m(r"^add\s+(?:a\s+)?row\s+to\s+(?:the\s+)?(.+?)(?:\s+sheet|\.csv)?\s+with\s+(.+)$", t)
    if m:
        sheet, values_str = m.group(1).strip(), m.group(2).strip()
        parts = [p.strip() for p in re.split(r",|\s+and\s+", values_str) if p.strip()]
        return Route("sheet_add_row", {"sheet": sheet, "values": parts})


@rule
def _sheet_read(t):
    m = _m(r"^read\s+(?:my\s+|the\s+)?(.+?)\s+sheet$", t) or _m(r"^read\s+(?:the\s+)?sheet\s+(?:called\s+|named\s+)?(.+)$", t)
    if m:
        return Route("sheet_read", {"sheet": m.group(1).strip()})


@rule
def _read(t):
    if re.search(r"\b(?:e-?mails?|mail|inbox|notifications?|news|headlines)\b", t, re.I):
        return None                                      # handled by the email and news rules, not file reading
    m = _m(r"^read\s+(?:out\s+)?(?:me\s+)?(.+)$", t)
    if not m:
        m = _m(r"^(.+?)\s+(?:padho|padh do|पढ़ो|पढ़ दो|chaduvu|చదువు)$", t)
    if m:
        return Route("read_file", {"path": _file_ref(m.group(1))})


@rule
def _delete(t):
    m = _m(rf"^(?:empty|clear|clear out|clean out)\s+(?:the\s+|my\s+)?(.+?)(?:\s+folder)?$", t)
    if not m:
        m = _m(rf"^(.+?)\s+(?:folder\s+)?(?:khali karo|खाली करो|khali cheyyi|ఖాళీ చేయి)$", t)
    if m and not re.search(r"recycle|bin|trash", m.group(1), re.I):
        return Route("delete_files", {"folder": _name(m.group(1))})
    m = _m(r"^(?:delete|remove|trash|erase)\s+(.+)$", t) or _m(rf"^(.+?)\s+(?:{_DELETE_END})$", t)
    if m:
        return Route("delete_files", {"paths": [_file_ref(m.group(1))]})


@rule
def _reminder(t):
    unit = r"seconds?|secs?|minutes?|mins?|hours?|hrs?|ghante|ghanta|घंटे|घंटा|मिनट|सेकंड|nimishalu|nimisham|నిమిషాలు|నిమిషాల|gantalu|గంటలు|గంటల"
    m = (_m(rf"^remind me\s+(?:in|after)\s+({NUM})\s+({unit})(?:\s+(?:to|about|that)\s+(.+))?$", t)
         or _m(rf"^set (?:a )?(?:reminder|timer)\s+(?:for|in)\s+({NUM})\s+({unit})(?:\s+(?:to|about|for)\s+(.+))?$", t))
    text = None
    if m:
        amount, word, text = to_int(m.group(1)), m.group(2), m.group(3)
    else:
        m = _m(rf"^remind me\s+(?:to|about)\s+(.+?)\s+(?:in|after)\s+({NUM})\s+({unit})$", t)
        if m:
            text, amount, word = m.group(1), to_int(m.group(2)), m.group(3)
        else:
            m = _m(rf"^({NUM})\s+({unit})\s+(?:baad|बाद|tarvata|tarvatha|తర్వాత)\s+(?:mujhe\s+|naaku\s+)?(?:(.+?)\s+)?"
                   r"(?:yaad dilao|yaad dila do|याद दिलाओ|gurthu cheyyi|gurtu cheyyi|గుర్తు చేయి)$", t)
            if not m:
                return None
            amount, word, text = to_int(m.group(1)), m.group(2), m.group(3)
    if amount is None:
        return None
    word = word.lower()
    if word.startswith(("sec", "सेकंड")):
        seconds = amount
    elif word.startswith(("hour", "hr", "ghant", "घंट", "gantal", "గంట")):
        seconds = amount * 3600
    else:
        seconds = amount * 60
    if not 1 <= seconds <= 7 * 24 * 3600:
        return None
    return Route("reminder", {"seconds": seconds, "text": (text or "Reminder").strip()})


@rule
def _close_window(t):
    if _m(r"^close\s+(?:this|the|current|that)?\s*(?:window|app|application)$|^close (?:this|it)$|"
          r"^(?:ye|yeh|is|ee)\s+window\s+(?:band karo|band kar do|close karo|close cheyyi|moosey|moosi veyyi)$|"
          r"^(?:यह|ये|इस) विंडो (?:को )?बंद करो$|^ఈ విండో (?:మూసివేయి|మూసేయి|క్లోజ్ చేయి)$", t):
        return Route("close_window")


@rule
def _show_desktop(t):
    if _m(_DESKTOP, t):
        return Route("show_desktop")


@rule
def _screenshot(t):
    if _m(r"^(?:take|capture|grab)\s+(?:a\s+)?(?:screenshot|screen shot|screen capture)$|"
          r"^(?:screenshot|screen shot)(?:\s+(?:lo|le lo|lelo|teesko|teeyi|theeyi))?$|"
          r"^स्क्रीनशॉट (?:लो|ले लो)$|^స్క్రీన్‌షాట్ (?:తీయి|తీసుకో)$", t):
        return Route("screenshot")


@rule
def _calendar_create(t):
    # "at a" and "and a" are how speech models often write "add a"
    m = _m(r"^(?:add|create|schedule|set up|book|put|(?:at|and|ad)(?=\s+an?\s))\s+(?:a\s+|an\s+)?(.+)$", t)
    body = m.group(1) if m else None
    if body is None:
        m = _m(r"^(.+?)\s+(?:add karo|schedule karo|rakho|जोड़ो|रखो|add cheyyi|schedule cheyyi|pettu|పెట్టు|జోడించు)$", t)
        body = m.group(1) if m else None
    if body is None:
        return None
    when, rest = parse_when(body, _now())
    if when is None:
        return None
    title = re.sub(r"^(?:a|an|the|ek|oka)\s+", "", rest, flags=re.I).strip()
    title = re.sub(r"\s+(?:to|in|on)\s+(?:my\s+|the\s+)?calendar$", "", title, flags=re.I).strip()
    return Route("calendar_create", {"title": title or "Event", "start": when.strftime("%Y-%m-%dT%H:%M")})


@rule
def _open_app(t):
    m = _m(rf"^(?:{_OPEN})\s+(?:the\s+|my\s+)?(.+?)(?:\s+app)?$", t) or _m(rf"^(.+?)\s+(?:{_OPEN_END})$", t)
    if m:
        name = _name(m.group(1))
        # An app name is a few words; "open an issue in me/ares titled ..." is a request for the model.
        if len(name) <= 40 and len(name.split()) <= 4 and not re.search(r"[/@]|\b(?:titled|saying|issue|about)\b", name, re.I):
            return Route("open_app", {"app": name})


@rule
def _team(t):
    m = _m(r"^(?:ask|consult|check with) (?:the |my )?(?:agent |ai )?team(?: about| whether| to work out)?,? (.+)$", t)
    if m:
        return Route("ask_team", {"question": m.group(1).strip()})


def _installed_app(name: str) -> bool:
    """Apps that have a real Windows app as well as a website (Spotify, WhatsApp...): prefer the app."""
    return name.strip().lower() in ("spotify", "whatsapp", "telegram", "discord", "notion", "figma", "netflix")


def _now() -> datetime:  # replaced in tests
    return datetime.now()


class Router:
    def __init__(self, registry, store=None):
        self.registry = registry
        self.store = store

    def forbidden(self, text: str) -> bool:
        return bool(NEVER_BY_COMMAND.search(text))

    def route(self, text: str) -> Route | None:
        """text must already be normalized."""
        for fn in _RULES:
            found = fn(text)
            if found and found.tool in self.registry:
                return found
        if self.store:
            learned = self.store.learned(text)
            if learned and learned[0] in self.registry:
                return Route(learned[0], learned[1], source="learned")
        return None

    def suggestions(self, text: str, limit: int = 2) -> list[str]:
        """Closest example commands, for 'did you mean'."""
        scored = []
        low = text.lower()
        for tool in self.registry.all():
            for example in tool.examples:
                ratio = difflib.SequenceMatcher(None, low, normalize(example).lower()).ratio()
                scored.append((ratio, example, tool.name))
        scored.sort(reverse=True)
        out, seen = [], set()
        for ratio, example, name in scored:
            if ratio < 0.55 or name in seen:
                continue
            seen.add(name)
            out.append(example)
            if len(out) == limit:
                break
        return out
