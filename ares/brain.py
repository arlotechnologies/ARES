"""Slow path: a local language model (Ollama) handles requests the rules missed.

Design, from measurements on a 15 W laptop (about 28 prompt tokens/s, 8 output tokens/s):

- One call per request. The model returns the tool, its arguments, or a spoken reply.
- A fixed system prompt holding every tool. It never changes, so the engine keeps it
  cached and only reads the new sentence each time. (Sending a different tool subset per
  request was tried first and was several times slower, because nothing could be reused.)
- Guaranteed-valid output: the reply is constrained by a JSON schema, then the arguments
  are validated again by the tool registry and pass through the safety layer.
- The model only ever sees the user's own sentences and tool descriptions. Text read from
  files, web pages or the screen is never sent to it.
"""
from __future__ import annotations

import json
import math
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import urlsplit

INTRO = (
    "You are ARES, a warm, quick-witted voice assistant on the user's Windows laptop, like Siri or Alexa at their best. "
    "The user speaks English, Hindi, Telugu or a mix. For each message reply with JSON only.\n"
    "If one tool does what the user asked: {\"tool\": name, \"args\": {...}}.\n"
    "If no tool fits (a question, small talk, or something you cannot do): "
    "{\"tool\": \"none\", \"args\": {}, \"reply\": your answer}.\n"
    "How to answer: the reply is spoken aloud. Lead with the answer itself, then stop: usually one sentence, "
    "never more than three. Sound natural and friendly, like a person, in the user's language. Say numbers, "
    "dates and units the way people say them. No lists, markdown, links, emoji or filler like \"Great question\". "
    "Never say you are an AI or a language model. If you truly do not know, say so in a few words. "
    "For facts about people, places or things use look_up; for news, prices, scores, results or anything that "
    "changes, use web_answer (or the weather or news tool) instead of guessing. "
    "When the user tells you something about themselves to keep, use remember_fact. "
    "Use what you know about the user (given before each message) when it helps, without repeating it back.\n"
    "Rules for args: use only what the user said; leave out anything they did not mention; never invent "
    "file paths, names or numbers. For a file the user calls this, that or it, use \"@selected\"."
)

# How to fill each tool's arguments. Kept short: every token here is read once, then cached.
GUIDE = {
    "open_app": "app = the app's English name (chrome, notepad, calculator, vs code...).",
    "open_url": "url = the site's address, such as wikipedia.org.",
    "web_search": "query = just the thing to look up.",
    "look_up": "query = just the person, place or thing, such as taj mahal or sundar pichai.",
    "web_answer": "question = the user's whole question, as asked.",
    "remember_fact": "text = the fact in the user's words, such as my sister's name is priya.",
    "open_folder": "folder = downloads, documents, desktop, pictures, music or videos.",
    "read_file": "path = the file name said, or \"@selected\".",
    "create_folder": "name = a short folder name. parent only if a location was said.",
    "create_file": "text = the note's content without the instruction words. name only if a title was said.",
    "move_file": "path = the file name said or \"@selected\"; dest = the destination folder name.",
    "rename_file": "path = the file name said or \"@selected\"; new_name = the new name.",
    "delete_files": "paths = [file names said, or \"@selected\"]. folder only to empty a whole folder.",
    "set_volume": "level only for a stated number. Otherwise delta: too loud/quieter = -20, louder/can't hear = 20. Never both.",
    "mute": "on = true to silence, false to bring sound back.",
    "set_brightness": "level only for a stated number. Otherwise delta: too bright/glare = -30, too dim/dark = 30. Never both.",
    "set_theme": "mode = dark or light.",
    "calendar_read": "day = today or tomorrow.",
    "calendar_create": "title = the event; start = YYYY-MM-DDTHH:MM worked out from Now.",
    "reminder": "seconds = the delay in seconds; text = what to be reminded of.",
    "build_project": "description = what to build, in a few of the user's words.",
    "sheet_add_row": "sheet = the spreadsheet name; values = list of values to add.",
    "sheet_read": "sheet = the spreadsheet name to read.",
    "whatsapp_message": "phone = the recipient's phone number with country code; text = the message.",
    "spotify_play": "query = artist, track, or playlist to play on Spotify.",
    "spotify_pause": "no args needed to pause playback.",
    "spotify_next": "no args needed to skip track.",
    "youtube_play": "query = video, tutorial, or song to search and play on YouTube.",
    "github_repo": "repo = username/repo on GitHub (e.g. torvalds/linux).",
    "github_search": "query = repository or code topic to search.",
    "maps_search": "query = place, cafe, or address to find on Google Maps.",
    "maps_directions": "destination = place to go to; origin = starting place if stated.",
    "gmail_compose": "to = email address; subject = title; body = message body.",
    "meet_start": "no args needed to start instant Google Meet.",
    "notes_add": "text = quick note or idea to jot down.",
    "notes_list": "no args needed to read saved notes.",
    "twitter_compose": "text = tweet or post content.",
    "calculate": "expression = math calculation to evaluate.",
    "convert_unit": "value = number; from_unit = original unit; to_unit = target unit.",
    "system_info": "no args needed to inspect laptop specs.",
    "battery_status": "no args needed to check battery percentage.",
}

# Worked examples. None of these sentences appear in scripts/model_check.py.
EXAMPLES = [
    ("this is hurting my ears", {"tool": "set_volume", "args": {"delta": -20}}),
    ("make a place for my tax papers", {"tool": "create_folder", "args": {"name": "Tax Papers"}}),
    ("name this one budget 2026", {"tool": "rename_file", "args": {"path": "@selected", "new_name": "budget 2026"}}),
    ("note that the plumber comes on Monday", {"tool": "create_file", "args": {"text": "The plumber comes on Monday."}}),
    ("shift invoice.pdf into documents", {"tool": "move_file", "args": {"path": "invoice.pdf", "dest": "documents"}}),
    ("screen bahut dim hai", {"tool": "set_brightness", "args": {"delta": 30}}),
    ("naaku paint kavali", {"tool": "open_app", "args": {"app": "paint"}}),
    ("what is two plus two", {"tool": "none", "args": {}, "reply": "Four."}),
    ("who painted the mona lisa", {"tool": "look_up", "args": {"query": "mona lisa"}}),
    ("how are you", {"tool": "none", "args": {}, "reply": "I'm doing great, thanks for asking. What can I do for you?"}),
]

_NONE_TOOL = re.compile(r'"tool"\s*:\s*"none"')
_REPLY_START = re.compile(r'"reply"\s*:\s*"')
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "n": " ", "t": " ", "r": " ", "b": "", "f": ""}


def partial_reply(buffer: str) -> str | None:
    """The reply text written so far inside a JSON answer that is still arriving, or None when the answer is a
    tool call or the reply has not started. Stops before a half-written escape."""
    if not _NONE_TOOL.search(buffer):
        return None
    start = _REPLY_START.search(buffer)
    if not start:
        return None
    out, i = [], start.end()
    while i < len(buffer):
        ch = buffer[i]
        if ch == '"':
            break
        if ch == "\\":
            if i + 1 >= len(buffer):
                break
            code = buffer[i + 1]
            if code == "u":
                if i + 6 > len(buffer):
                    break
                try:
                    out.append(chr(int(buffer[i + 2:i + 6], 16)))
                except ValueError:
                    pass
                i += 6
                continue
            out.append(_ESCAPES.get(code, code))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


_WORD = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)
_STOP = set("a an the to of in on at for my me i you it is are be do can could would please and or "
            "this that with from by some any need want like get make have has so too very just".split())
HINTS = {
    "open_app": "application program start use", "close_window": "exit quit shut window",
    "show_desktop": "hide windows clear screen", "open_url": "website site page visit link",
    "web_search": "find look internet online information",
    "look_up": "who what tell about fact facts history person place define wikipedia",
    "web_answer": "latest live current today now score won result price cost update happened recent search",
    "remember_fact": "remember note keep mind fact about me my", "open_folder": "directory explorer browse files",
    "read_file": "contents aloud say what written", "create_folder": "directory place somewhere keep store organise",
    "create_file": "jot write down memo text", "move_file": "transfer put shift relocate",
    "rename_file": "name change call title", "delete_files": "remove erase trash rid junk discard clean bin",
    "clock": "hour now clock", "set_volume": "loud quiet louder softer sound audio speaker",
    "mute": "silent silence quiet sound", "set_brightness": "screen dim bright display light",
    "set_theme": "dark light night appearance colours", "set_font_size": "letters bigger larger smaller size",
    "screenshot": "capture screen picture snap", "calendar_read": "schedule agenda events meetings busy",
    "calendar_create": "appointment event schedule meeting book", "reminder": "timer alarm alert later forget",
    "build_project": "website app code develop program create",
    "sheet_add_row": "csv spreadsheet table row add append expenses",
    "sheet_read": "csv spreadsheet table read show rows data",
    "whatsapp_message": "whatsapp message chat text send phone contact",
    "spotify_play": "spotify music song track artist album playlist play listen",
    "spotify_pause": "spotify pause stop song music audio",
    "spotify_next": "spotify skip next song track",
    "youtube_play": "youtube video watch song clip channel clip",
    "github_repo": "github repo repository code project open",
    "github_search": "github search code repos developers",
    "maps_search": "maps place location restaurant directions navigate cafe find",
    "maps_directions": "maps directions route drive navigate travel reach",
    "gmail_compose": "email mail gmail draft write compose send",
    "meet_start": "meet google call video conference meeting huddle",
    "notes_add": "note jot down remember thought scratchpad",
    "notes_list": "notes list read what thoughts notebook",
    "twitter_compose": "twitter tweet post x status",
    "calculate": "calculate math arithmetic solve compute",
    "convert_unit": "convert units miles kilometers pounds celsius",
    "system_info": "system specs laptop cpu ram memory hardware specifications",
    "battery_status": "battery charge percentage power laptop",
}


def _tokens(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text) if w.lower() not in _STOP]


class Brain:
    def __init__(self, cfg, registry, transport=None, stream_transport=None):
        self.cfg = cfg
        self.registry = registry
        self._transport = transport or self._http
        self._stream_transport = stream_transport or self._http_stream
        self.on_partial = None              # called with the spoken reply so far while it is being written
        self._seen: tuple[float, bool] = (0.0, False)
        self._turns: list[dict] = []        # recent exchanges, so follow-ups and chat have context
        self.profile = None                 # returns what ARES remembers about the owner; set by the engine
        self._system, self._schema = self._build()

    def refresh(self) -> None:
        """Rebuild system prompt and schema when tools change (e.g. connectors loaded)."""
        self._system, self._schema = self._build()
        self._turns = []

    @staticmethod
    def _json_schema(spec: dict) -> dict:
        """ARES's own "any" type is not JSON Schema; drop it so the model server accepts the schema."""
        if spec.get("type") == "any":
            return {}
        if spec.get("type") == "array" and (spec.get("items") or {}).get("type") == "any":
            return {"type": "array"}
        return spec

    # ------------------------------------------------------------ transport
    def _base(self) -> str:
        url = self.cfg["llm"]["url"].rstrip("/")
        host = urlsplit(url).hostname
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise RuntimeError("The model server must be on this computer")
        return url

    def _http(self, path: str, payload: dict | None, timeout: float) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self._base() + path, data=data,
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.loads(reply.read().decode("utf-8"))

    def available(self) -> bool:
        return self._local_ready() or self.online_ready()

    def _visible(self, tool) -> dict:
        """Parameters the model may fill. Internal ones are set by ARES itself."""
        return {name: spec for name, spec in tool.params.items() if name not in tool.internal}

    def _build(self) -> tuple[str, dict]:
        lines, union = [INTRO, "", "Tools:"], {}
        for tool in self.registry.all():
            params = self._visible(tool)
            for key, spec in params.items():
                clean = self._json_schema(spec)
                # Two tools may use one name for different types: then the schema accepts either.
                union[key] = clean if union.get(key, clean) == clean else {}
            signature = ", ".join(params) or "no args"
            guide = GUIDE.get(tool.name, "")
            lines.append(f"- {tool.name}({signature}): {tool.description}." + (f" {guide}" if guide else ""))
        lines += ["", "Examples:"]
        for said, answer in EXAMPLES:
            lines.append(f"User: {said}\n{json.dumps(answer, ensure_ascii=False)}")
        names = [tool.name for tool in self.registry.all()] + ["none"]
        schema = {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "enum": names},
                "args": {"type": "object", "properties": union},
                "reply": {"type": "string"},
            },
            "required": ["tool", "args"],
        }
        return "\n".join(lines), schema

    def retrieve(self, text: str, k: int = 8):
        """The k tools sharing the most (rare) words with text. Not used for prompting on small
        tool sets, where a fixed cached prompt is faster; kept for diagnostics and large sets."""
        tools = self.registry.all()
        docs = {t.name: set(_tokens(" ".join((t.name.replace("_", " "), t.description,
                                               HINTS.get(t.name, ""), *t.examples))))
                for t in tools}
        query = set(_tokens(text))
        scored = []
        for tool in tools:
            score = sum(math.log(1 + len(tools) / sum(1 for d in docs.values() if word in d))
                        for word in query & docs[tool.name])
            scored.append((score, tool))
        if not any(score for score, _ in scored):
            return tools
        scored.sort(key=lambda pair: -pair[0])
        return [tool for _, tool in scored[:k]]

    # ------------------------------------------------------------ the call
    def _ask(self, text: str) -> dict:
        llm = self.cfg["llm"]
        now = datetime.now()
        # "Now" goes at the end, with the sentence, so everything before it stays cached.
        user = f"Now: {now:%A %Y-%m-%d %H:%M}\nUser: {text}"
        about = self._about()
        if about:
            user = f"About the user: {about}\n{user}"
        payload = {
            "model": llm["model"],
            "stream": False,
            "keep_alive": llm["keep_alive"],       # the model unloads after this idle time
            "format": self._schema,                # reply must match this JSON schema
            "options": {"temperature": 0, "num_predict": 160},
            "messages": [{"role": "system", "content": self._system}, *self._turns,
                         {"role": "user", "content": user}],
        }
        content = self._first_answer(payload)
        data = json.loads(content)
        self._turns += [{"role": "user", "content": user}, {"role": "assistant", "content": content}]
        if len(self._turns) > 12:                  # trim in one step so the cache is not broken every turn
            del self._turns[:-6]
        return data if isinstance(data, dict) else {}

    def _about(self) -> str:
        try:
            return (self.profile() if self.profile else "") or ""
        except Exception:
            return ""

    def ask_json(self, system: str, user: str, schema: dict) -> dict:
        """One schema-constrained answer outside the command flow (used by the agent team)."""
        llm = self.cfg["llm"]
        messages = [{"role": "user", "content": user}]
        if llm.get("provider", "ollama") != "ollama":
            from . import providers
            content = providers.complete(self.cfg, system, messages, schema)
        else:
            payload = {"model": llm["model"], "stream": False, "keep_alive": llm["keep_alive"], "format": schema,
                       "options": {"temperature": 0.3, "num_predict": 400},
                       "messages": [{"role": "system", "content": system}, *messages]}
            if llm.get("think") is not None:
                payload["think"] = llm["think"]
            content = self._transport("/api/chat", payload, 300)["message"]["content"]
        try:
            data = json.loads(content)
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    def _local(self, payload: dict) -> str:
        llm = self.cfg["llm"]
        if llm.get("provider", "ollama") != "ollama":
            from . import providers                # another app on this laptop (LM Studio, Jan...)
            return providers.complete(self.cfg, self._system, payload["messages"][1:], self._schema)
        payload = dict(payload)
        if llm.get("think") is not None:
            payload["think"] = llm["think"]        # thinking mode makes a small model many times slower
        try:
            reply = self._transport("/api/chat", payload, 180)
        except urllib.error.HTTPError:
            if "think" not in payload:
                raise
            payload.pop("think")                   # some models reject the option
            reply = self._transport("/api/chat", payload, 180)
        return reply["message"]["content"]

    def _http_stream(self, path: str, payload: dict, timeout: float):
        """Ollama's streamed reply: one JSON object per line."""
        request = urllib.request.Request(self._base() + path, data=json.dumps(payload).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            for line in reply:
                line = line.strip()
                if line:
                    yield json.loads(line.decode("utf-8"))

    def _local_streamed(self, payload: dict) -> str:
        """Like _local, but passes the reply out while it is written, so speech can start on the first sentence."""
        llm = self.cfg["llm"]
        payload = dict(payload, stream=True)
        if llm.get("think") is not None:
            payload["think"] = llm["think"]
        try:
            chunks = list(self._stream_chunks(payload))
        except urllib.error.HTTPError:
            if "think" not in payload:
                raise
            payload.pop("think")
            chunks = list(self._stream_chunks(payload))
        return "".join(chunks)

    def _stream_chunks(self, payload: dict):
        text, said = "", ""
        for part in self._stream_transport("/api/chat", payload, 180):
            piece = (part.get("message") or {}).get("content") or ""
            if piece:
                text += piece
                yield piece
                reply = partial_reply(text)
                if reply and reply != said and self.on_partial:
                    said = reply
                    try:
                        self.on_partial(reply)
                    except Exception:
                        pass
            if part.get("done"):
                break

    def _online(self, payload: dict) -> str:
        from . import providers
        online = self.cfg["llm"]["online"]
        view = {"llm": {**self.cfg["llm"], "provider": online["provider"], "model": online["model"]}}
        return providers.complete(view, self._system, payload["messages"][1:], self._schema)

    def online_ready(self) -> bool:
        llm = self.cfg["llm"]
        online = llm.get("online") or {}
        if not (llm.get("use_online") and online.get("provider") and online.get("model")):
            return False
        from . import providers
        return bool(providers.load_key(online["provider"]))

    def _first_answer(self, payload: dict) -> str:
        """Ask every ready engine at once and keep the first valid answer. Online engines only join when the
        user switched them on; by default only the model on this laptop is asked."""
        engines = [("local", self._local)] if self._local_ready() else []
        if self.online_ready():
            engines.append(("online", self._online))
        if not engines:
            engines = [("local", self._local)]     # let it fail with its own clear message
        if len(engines) == 1:
            self.last_engine = engines[0][0]
            if (engines[0][0] == "local" and self.on_partial
                    and self.cfg["llm"].get("provider", "ollama") == "ollama"):
                return self._local_streamed(payload)
            return engines[0][1](payload)
        import queue as _queue
        import threading as _threading
        results: _queue.Queue = _queue.Queue()

        def run(name, call):
            try:
                text = call(payload)
                data = json.loads(text)
                if isinstance(data, dict) and data.get("tool"):
                    results.put((name, text, None))
                    return
                results.put((name, None, ValueError("unusable answer")))
            except Exception as error:
                results.put((name, None, error))

        for name, call in engines:
            _threading.Thread(target=run, args=(name, call), daemon=True, name=f"ares-engine-{name}").start()
        last_error: Exception | None = None
        for _ in engines:
            name, text, error = results.get(timeout=200)
            if text is not None:
                self.last_engine = name    # the slower engine finishes in the background and is ignored
                return text
            last_error = error
        raise last_error or RuntimeError("No engine answered.")

    def _local_ready(self) -> bool:
        checked, ok = getattr(self, "_local_seen", (0.0, False))
        if time.time() - checked < 30:
            return ok
        try:
            if self.cfg["llm"].get("provider", "ollama") == "ollama":
                self._transport("/api/tags", None, 0.5)
            else:
                urllib.request.urlopen(self.cfg["llm"].get("base_url", "").rstrip("/") + "/models", timeout=0.5).read(1)
            ok = True
        except Exception:
            ok = False
        self._local_seen = (time.time(), ok)
        return ok

    def warm(self) -> None:
        """Load the model and cache the fixed prompt, so the first real request is fast."""
        try:
            if self.cfg["llm"].get("provider", "ollama") == "ollama":
                self._transport("/api/chat", {"model": self.cfg["llm"]["model"], "messages": [],
                                              "stream": False, "keep_alive": self.cfg["llm"]["keep_alive"]}, 180)
        except Exception:
            pass

    def choose(self, text: str) -> tuple[str | None, dict, str]:
        """Returns (tool name or None, arguments, spoken reply when no tool fits)."""
        data = self._ask(text)
        name = data.get("tool")
        if name in (None, "none") or name not in self.registry:
            return None, {}, str(data.get("reply") or "").strip()[:600]
        tool = self.registry.get(name)
        allowed = self._visible(tool)
        raw = data.get("args") if isinstance(data.get("args"), dict) else {}
        args = {k: v for k, v in raw.items() if k in allowed and v not in (None, "", [])}
        if "level" in args and "delta" in args:    # the model was told never to send both
            args.pop("level" if args["delta"] else "delta")
        return name, args, ""
