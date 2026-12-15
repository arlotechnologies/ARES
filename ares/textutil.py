"""Text helpers shared by the router and the safety layer.

Hindi and Telugu word lists here were written without a native-speaker review.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta

def fold(text: str) -> str:
    """Same spelling for every way a script can write a word: NFC, no nukta, no zero-width joiners."""
    text = unicodedata.normalize("NFC", text)
    return text.replace("\u093c", "").replace("\u200c", "").replace("\u200d", "")


# Whisper often writes the name as one of these; "Iris" and "Harris" are left out because they are real names.
WAKE_NAMES = r"(?:ares|aries|aris|aires|ayres|arez|eris|arys)"
WAKE = fold(rf"(?:(?:hey|ok|okay)[,\s]+)?{WAKE_NAMES}")
_WAKE_RE = re.compile(rf"^{WAKE}(?:\s+|$)", re.I)
_POLITE_RE = re.compile(fold(
    r"^(?:please|pls|plz|kindly|can you|could you|will you|would you|zara|कृपया|దయచేసి)\s+"
    r"|\s+(?:please|pls|plz|for me)$"),
    re.I,
)


def normalize(text: str) -> str:
    """Trim, drop sentence punctuation, the wake word and polite words. Case is kept."""
    t = fold(text or "").strip().replace("’", "'")
    t = re.sub(r"[\"“”‘()\[\]]", " ", t)
    t = re.sub(r"[.,!?;:…।]+(?=\s|$)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = _WAKE_RE.sub("", t).strip()
    previous = None
    while previous != t:
        previous = t
        t = _POLITE_RE.sub("", t).strip()
    return t


def has_wake_word(text: str) -> bool:
    t = fold(text or "").strip()
    t = re.sub(r"^[\s\"'“‘]+", "", t)
    return bool(re.match(rf"^{WAKE}(?:\W|$)", t, re.I))


# ---------------------------------------------------------------- numbers
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
         "eighteen", "nineteen"]
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}
_WORD = "|".join(_ONES + list(_TENS) + ["hundred", "a hundred", "one hundred"])
NUM = rf"(?:\d+|(?:{_WORD})(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?)"
_NUM_RE = re.compile(rf"(?<![\w.]){NUM}(?![\w])", re.I)


def to_int(token: str) -> int | None:
    token = token.strip().lower()
    try:
        return int(token)  # also accepts Devanagari and Telugu digits
    except ValueError:
        pass
    if token in ("hundred", "a hundred", "one hundred"):
        return 100
    parts = re.split(r"[ -]", token)
    total = 0
    for part in parts:
        if part in _ONES:
            total += _ONES.index(part)
        elif part in _TENS:
            total += _TENS[part]
        else:
            return None
    return total


def find_number(text: str) -> int | None:
    match = _NUM_RE.search(text)
    return to_int(match.group(0)) if match else None


# ---------------------------------------------------------------- yes / no / stop
YES_STRICT = {"yes", "yes please", "yes confirm", "confirm", "confirmed", "yes do it",
              "haan", "han", "haan karo", "ji haan", "हाँ", "हां", "जी हाँ",
              "avunu", "avnu", "అవును"}
YES_LOOSE = YES_STRICT | {"ok", "okay", "sure", "yeah", "yep", "do it", "go ahead",
                          "theek hai", "thik hai", "ठीक है", "kar do", "कर दो",
                          "sare", "sarey", "సరే", "cheyyi", "చేయి"}
NO = {"no", "nope", "no thanks", "cancel", "cancel it", "don't", "dont", "never mind",
      "nahi", "nahin", "mat karo", "नहीं", "मत करो", "rehne do",
      "vaddu", "oddu", "వద్దు", "kaadu", "కాదు"}
STOP = {"stop", "stop it", "stop now", "stop everything", "cancel everything", "abort",
        "ruko", "ruk jao", "bas", "रुको", "रुक जाओ", "बस",
        "aagu", "aapu", "aapey", "ఆగు", "ఆపు"}


YES_STRICT, YES_LOOSE, NO, STOP = ({fold(w) for w in group} for group in (YES_STRICT, YES_LOOSE, NO, STOP))


def _key(text: str) -> str:
    return normalize(text).lower()


def is_stop(text: str) -> bool:
    return _key(text) in STOP


def is_yes(text: str, strict: bool = False) -> bool:
    return _key(text) in (YES_STRICT if strict else YES_LOOSE)


def is_no(text: str) -> bool:
    return _key(text) in NO


# ---------------------------------------------------------------- dates and times
_DAYS = [
    ("day after tomorrow", 2), ("parso", 2), ("परसों", 2), ("ellundi", 2), ("ఎల్లుండి", 2),
    ("tomorrow", 1), ("kal", 1), ("कल", 1), ("repu", 1), ("రేపు", 1),
    ("today", 0), ("tonight", 0), ("aaj", 0), ("आज", 0), ("ee roju", 0), ("ivala", 0), ("ఈ రోజు", 0),
]
_DAYS = [(fold(word), offset) for word, offset in _DAYS]
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december"]
_MONTH_RE = "|".join(f"{m}|{m[:3]}" for m in _MONTHS)
_AMPM = fold(r"a\.?m\.?|p\.?m\.?|baje|बजे|gantalaku|గంటలకు")
_TIME_RE = re.compile(
    rf"(?<!\S)(?P<at>at\s+)?(?P<h>\d{{1,2}})(?::(?P<m>\d{{2}}))?\s*(?P<ap>{_AMPM})?(?!\S)", re.I)


def _cut(text: str, start: int, end: int) -> str:
    return (text[:start] + " " + text[end:]).strip()


def parse_when(text: str, now: datetime | None = None):
    """Find a date and time in text. Returns (datetime or None, text without them)."""
    now = now or datetime.now()
    rest = text
    day = None

    for word, offset in _DAYS:
        match = re.search(rf"(?<!\S)(?:on\s+)?{re.escape(word)}(?!\S)", rest, re.I)
        if match:
            day = (now + timedelta(days=offset)).date()
            rest = _cut(rest, match.start(), match.end())
            break
    if day is None:
        match = re.search(rf"(?<!\S)(?:on\s+|next\s+|this\s+)?({'|'.join(_WEEKDAYS)})(?!\S)", rest, re.I)
        if match:
            target = _WEEKDAYS.index(match.group(1).lower())
            ahead = (target - now.weekday()) % 7 or 7
            day = (now + timedelta(days=ahead)).date()
            rest = _cut(rest, match.start(), match.end())
    if day is None:
        match = (re.search(rf"(?<!\S)(?:on\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_RE})(?!\S)", rest, re.I)
                 or re.search(rf"(?<!\S)(?:on\s+)?({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?!\S)", rest, re.I))
        if match:
            a, b = match.group(1), match.group(2)
            number, month = (a, b) if a.isdigit() else (b, a)
            month_index = [m[:3] for m in _MONTHS].index(month.lower()[:3]) + 1
            try:
                candidate = now.date().replace(month=month_index, day=int(number))
                if candidate < now.date():
                    candidate = candidate.replace(year=candidate.year + 1)
                day = candidate
                rest = _cut(rest, match.start(), match.end())
            except ValueError:
                pass

    clock = None
    for match in _TIME_RE.finditer(rest):
        if not (match.group("at") or match.group("m") or match.group("ap")):
            continue
        hour, minute = int(match.group("h")), int(match.group("m") or 0)
        marker = (match.group("ap") or "").lower().replace(".", "")
        if hour > 23 or minute > 59:
            continue
        if marker == "pm" and hour < 12:
            hour += 12
        elif marker == "am" and hour == 12:
            hour = 0
        elif marker not in ("am", "pm") and 1 <= hour <= 7:
            hour += 12  # "at 5" is taken as 5 in the afternoon; the confirm prompt shows it
        clock = (hour, minute)
        rest = _cut(rest, match.start(), match.end())
        break

    if day is None and clock is None:
        return None, text
    if clock is None:
        clock = (9, 0)
    if day is None:
        day = now.date()
        if (clock[0], clock[1]) <= (now.hour, now.minute):
            day = day + timedelta(days=1)
    when = datetime(day.year, day.month, day.day, clock[0], clock[1])
    rest = re.sub(fold(r"\s+(?:on|at|for|ko|को|ki|కి)$"), "", re.sub(r"\s+", " ", rest).strip(), flags=re.I)
    return when, rest


def friendly_time(when: datetime) -> str:
    hour = when.hour % 12 or 12
    return f"{when.strftime('%a')} {when.day} {when.strftime('%b')} at {hour}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'}"


# ---------------------------------------------------------------- speech clean-up
_FILLER = re.compile(r"(?<![\w'])(?:u+m+|u+h+|e+r+m*|h+m+|m{2,})(?![\w'])[,.]?\s*", re.I)
# Only explicit corrections: "..., no wait, ...", "scratch that", "sorry, I mean". Plain "I mean" is ordinary speech.
_CORRECTION = re.compile(r"(?:,\s*|\s+)(?:no,?\s+wait|scratch that|sorry,?\s+i mean|actually,?\s+no)[,.]?\s+", re.I)


def clean_speech(text: str) -> str:
    """Remove fillers (um, uh, er, hmm) and keep only the corrected part of a self-correction."""
    t = _FILLER.sub("", text or "")
    parts = _CORRECTION.split(t)
    if len(parts) > 1 and parts[-1].strip():
        head = parts[0]
        wake = re.match(rf"^\s*{WAKE}[,.]?\s+", head, re.I)   # keep "ARES" so the sentence is still addressed
        t = (wake.group(0) if wake else "") + parts[-1]
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"^[,.]\s*", "", t)
    return t


_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_URL = re.compile(r"\s*(?:https?://|www\.)\S+")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


def speakable(text: str) -> str:
    """Text fit to be read aloud: no markdown, links, bullets or emoji. Lines become sentences."""
    t = _LINK.sub(r"\1", text or "")
    t = _URL.sub("", t)
    t = _EMOJI.sub("", t)
    lines = []
    for line in t.splitlines():
        line = re.sub(r"^\s*(?:#{1,6}\s+|[-*\u2022]\s+|\d+[.)]\s+|>\s*)", "", line)
        line = re.sub(r"[*_`~]+", "", line)
        line = re.sub(r"\s+([.,!?])", r"\1", line)
        line = re.sub(r"\s{2,}", " ", line).strip()
        if line:
            lines.append(line)
    # Every line but the last gets a full stop if it has no ending of its own, so it is not read as one run-on.
    return " ".join(line if i == len(lines) - 1 or re.search(r"[.!?:;,]$", line) else line + "."
                    for i, line in enumerate(lines))
