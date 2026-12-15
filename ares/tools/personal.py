"""Personal: small talk, things ARES remembers about the owner, the home city, and the morning briefing.

Everything here stays on this laptop (the SQLite store). Remembered facts are added to what is sent to the
answering model so replies can use them; they are listed in History, where each one can be deleted.
"""
from __future__ import annotations

import re
from datetime import datetime

from ..registry import Registry, Result, Risk, Tool, ToolError

MAX_FACTS = 40
FACT_LENGTH = 200

_SMALL_TALK = {
    "greeting": "Hi! What can I do for you?",
    "thanks": "You're welcome.",
    "how": "I'm doing great, thanks for asking. What can I do for you?",
    "who": "I'm ARES, your assistant on this laptop. Ask me anything, or tell me what to do.",
    "night": "Good night. Sleep well.",
    "bye": "Bye for now. Just say ARES when you need me.",
}


def _small_talk(args, ctx) -> Result:
    return Result(True, _SMALL_TALK.get(args.get("kind", ""), _SMALL_TALK["greeting"]))


def clean_fact(text: str) -> str:
    """'that my sister's name is Priya' -> "My sister's name is Priya.\""""
    t = re.sub(r"^(?:that|this)\s+", "", (text or "").strip(), flags=re.I).strip(" .")
    if not t:
        return ""
    t = re.sub(r"^i\b", "I", t)
    return (t[0].upper() + t[1:])[:FACT_LENGTH] + "."


def _remember(args, ctx) -> Result:
    fact = clean_fact(args["text"])
    if len(fact) < 4:
        raise ToolError("What should I remember?")
    if ctx.store.count_facts() >= MAX_FACTS:
        raise ToolError(f"I can remember up to {MAX_FACTS} things. Delete some in History first.")
    ctx.store.add_fact(fact)
    return Result(True, "Okay, I'll remember that.", data={"fact": fact})


def _forget(args, ctx) -> Result:
    words = (args.get("text") or "").strip()
    if not words:
        raise ToolError("What should I forget?")
    removed = ctx.store.forget_facts(words)
    if not removed:
        return Result(True, f"I didn't have anything about {words}.")
    return Result(True, "Done, I've forgotten that." if removed == 1 else f"Done, I've forgotten {removed} things.")


def _recall(args, ctx) -> Result:
    facts = [row["text"] for row in ctx.store.facts()]
    city = ctx.store.recall("home_city")
    if city:
        facts.insert(0, f"You live in {city}.")
    if not facts:
        return Result(True, "Nothing yet. Say \"remember that\" and then what to keep.", data=[])
    text = " ".join(facts[:6])
    if len(facts) > 6:
        text += f" And {len(facts) - 6} more, listed in History."
    return Result(True, text.replace(" My ", " Your ").replace("My ", "Your ", 1).replace("I am ", "You are ")
                  .replace("I'm ", "You're "), data=facts)


def _set_city(args, ctx) -> Result:
    city = re.sub(r"\s+", " ", args["city"]).strip(" .").title()
    if not 2 <= len(city) <= 60:
        raise ToolError("Which city?")
    ctx.store.remember("home_city", city)
    return Result(True, f"Got it, you're in {city}. I'll use it for the weather and your morning briefing.")


def profile(store) -> str:
    """The short note about the owner that goes with each question to the model ('' when nothing is known)."""
    lines = [row["text"] for row in store.facts()[:20]]
    city = store.recall("home_city")
    if city:
        lines.insert(0, f"Lives in {city}.")
    text = " ".join(lines)
    return text[:900]


# ---------------------------------------------------------------- morning briefing
def _part_of_day(now: datetime) -> str:
    return "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"


def _briefing(args, ctx) -> Result:
    now = datetime.now()
    hour = now.hour % 12 or 12
    parts = [f"{_part_of_day(now)}! It's {hour}:{now.minute:02d} {'AM' if now.hour < 12 else 'PM'} "
             f"on {now:%A}, {now.day} {now:%B}."]
    online = ctx.cfg.allowed("browser")
    city = ctx.store.recall("home_city")
    if online and city:
        try:
            from ..builtin_connectors import weather
            parts.append(weather.today(city))
        except weather.WeatherError as error:
            parts.append(str(error))
        except Exception:
            parts.append("I couldn't get the weather just now.")
    elif not city:
        parts.append("Tell me your city, for example \"my city is Hyderabad\", and I'll add the weather.")
    if ctx.cfg.allowed("calendar"):
        from .calendar import _calendar_read
        parts.append(_calendar_read({"day": "today"}, ctx).message)
    if online:
        try:
            from ..builtin_connectors import news
            titles = news.top(limit=3)
            if titles:
                parts.append("In the news: " + "; ".join(titles) + ".")
        except Exception:
            pass
    text = " ".join(parts)
    vault = getattr(getattr(ctx, "engine", None), "vault", None)
    if vault is not None:
        vault.briefing(text)
    return Result(True, text)


def register(registry: Registry) -> None:
    registry.register(Tool(
        name="small_talk", description="Reply to a greeting, thanks, goodbye or 'how are you'",
        risk=Risk.READ_ONLY, permission=None, run=_small_talk, preview=lambda a: "Say hello?",
        params={"kind": {"type": "string", "enum": sorted(_SMALL_TALK)}}, required=("kind",),
        examples=("hi", "thank you", "how are you")))
    registry.register(Tool(
        name="remember_fact", description="Remember something about the user for later answers (kept on this laptop)",
        risk=Risk.READ_ONLY, permission=None, run=_remember, preview=lambda a: f"Remember: {a['text']}?",
        params={"text": {"type": "string", "maxLength": FACT_LENGTH}}, required=("text",),
        examples=("remember that my sister's name is priya", "remember i am vegetarian")))
    registry.register(Tool(
        name="forget_fact", description="Forget something ARES remembered about the user",
        risk=Risk.READ_ONLY, permission=None, run=_forget, preview=lambda a: f"Forget {a['text']}?",
        params={"text": {"type": "string", "maxLength": 120}}, required=("text",),
        examples=("forget my sister's name", "forget that i am vegetarian")))
    registry.register(Tool(
        name="recall_facts", description="Say what ARES remembers about the user",
        risk=Risk.READ_ONLY, permission=None, run=_recall, preview=lambda a: "Say what you remember?",
        examples=("what do you know about me", "what do you remember")))
    registry.register(Tool(
        name="set_home_city", description="Set the user's home city, used for weather and the morning briefing",
        risk=Risk.READ_ONLY, permission=None, run=_set_city, preview=lambda a: f"Set your city to {a['city']}?",
        params={"city": {"type": "string", "maxLength": 60}}, required=("city",),
        examples=("my city is hyderabad", "i live in pune")))
    registry.register(Tool(
        name="briefing", description="A short spoken briefing: time, weather, today's calendar and top headlines",
        risk=Risk.READ_ONLY, permission=None, run=_briefing, preview=lambda a: "Give your briefing?",
        examples=("good morning", "brief me", "what's my day like")))
