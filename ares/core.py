"""The engine: one entry point for typed and spoken commands.

Order for every sentence: hard stop -> pending confirmation -> undo -> rules ->
learned rules -> language model. Every tool call then goes through the safety layer.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from .config import Config
from .connectors import Connectors
from .context import Desk
from .registry import Clarify, Risk, Tool, ToolError
from .router import Route, Router
from .safety import NEVER_MESSAGE, Decision, Safety
from .sessions import Sessions
from .store import Store
from .textutil import find_number, is_stop, normalize
from .tools import UNDO, Ctx, build_registry
from .winutil import WinError


@dataclass
class Response:
    kind: str            # done | confirm | refused | clarify | cancelled | error | unknown
    text: str
    tool: str | None = None
    args: dict | None = None
    challenge: str | None = None
    data: Any = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Pending:
    tool: Tool
    args: dict
    decision: Decision
    route: Route
    text: str
    reprompted: bool = False


_UNDO_RE = re.compile(r"^(?:undo|undo that|undo it|take that back|revert that|wapas karo|वापस करो|"
                      r"venakki teesko|undo cheyyi|undo karo)$|^undo (?:the )?last (\S+)(?: (?:things?|actions?|commands?))?$",
                      re.I)


class Engine:
    def __init__(self, cfg: Config | None = None, store: Store | None = None, desk: Desk | None = None,
                 brain=None, notify: Callable[[dict], None] | None = None):
        self.cfg = cfg or Config()
        self.store = store or Store()
        self.desk = desk or Desk()
        self.registry = build_registry()
        self.safety = Safety(self.cfg)
        self.router = Router(self.registry, self.store)
        self.brain = brain
        self.notify = notify or (lambda event: None)
        self.ctx = Ctx(cfg=self.cfg, store=self.store, desk=self.desk, engine=self)
        self.connectors = Connectors(self.cfg, self.registry, on_change=self._on_connectors_change)
        self.connectors.load()
        self.pending: Pending | None = None
        self.history: list[dict] = []       # recent chat turns, for conversational answers
        self.sessions = Sessions(self.cfg)   # the conversation record shown in History (this laptop only)
        from .vault import Vault
        self.vault = Vault(self.cfg, self.store)   # what ARES remembers, as notes in an Obsidian vault
        self.store.on_memory_change = self.vault.push
        self._busy = False
        self._lock = threading.RLock()

    @property
    def brain(self):
        return self._brain

    @brain.setter
    def brain(self, value) -> None:
        """Whatever model is attached also gets what ARES remembers about the owner."""
        self._brain = value
        if value is not None:
            from .tools.personal import profile
            try:
                value.profile = lambda: profile(self.store)
            except AttributeError:
                pass

    # ------------------------------------------------------------ events
    def _state(self, state: str) -> None:
        self.notify({"type": "state", "state": state})

    def _on_connectors_change(self) -> None:
        if self.brain is not None:
            self.brain.refresh()
        self.notify({"type": "connectors", "connectors": self.connectors.status()})

    def announce(self, text: str) -> None:
        """Something ARES says on its own, such as a reminder."""
        self.notify({"type": "announce", "text": text})

    # ------------------------------------------------------------ entry point
    def handle(self, text: str, confidence: float = 1.0) -> Response:
        if is_stop(text):                       # hard stop never waits for the lock
            return self.stop()
        started = time.perf_counter()
        with self._lock:
            self.ctx.cancel.clear()
            self._busy = True
            self.vault.pull()                   # edits made in Obsidian count from this request on
            self._state("thinking")
            try:
                response = self._handle(text, confidence)
            except Exception as error:          # never let one bad command kill the loop
                response = Response("error", f"Something went wrong: {error}")
                self.store.log(text, None, None, None, "error", str(error))
            finally:
                self._busy = False
            self.notify({"type": "response", **response.to_dict()})
            self._state("idle")
            response.ms = round((time.perf_counter() - started) * 1000)
            response.engine = getattr(self.brain, "last_engine", "") if response.tool and response.kind != "error" else ""
            try:
                self.sessions.record(text, response)
                if self.sessions.enabled():
                    self.vault.log(text, response)
            except OSError:
                pass                            # a full disk must not stop ARES answering
            return response

    def active(self) -> bool:
        """True while a command is running or a confirmation is waiting."""
        return self._busy or self.pending is not None

    def stop(self) -> Response:
        self.ctx.cancel.set()
        had = self.active()
        self.pending = None
        if had:                                 # an overheard "stop" with nothing running is not logged
            self.store.log("stop", None, None, None, "cancelled", "hard stop")
        response = Response("cancelled", "I have stopped." if had else "Nothing was running.")
        self.notify({"type": "stop"})
        self.notify({"type": "response", **response.to_dict()})
        self._state("idle")
        return response

    def _handle(self, raw: str, confidence: float) -> Response:
        text = normalize(raw)
        if not text:
            return Response("unknown", "I didn't catch that.")

        # This refusal must run before both the fast rules and the model. Otherwise a
        # request containing a protected topic could still match a registered tool.
        if self.router.forbidden(text):
            self.store.log(raw, None, None, Risk.FORBIDDEN.value, "refused", NEVER_MESSAGE)
            return Response("refused", NEVER_MESSAGE)

        if self.pending:
            answer = self.safety.reply(text, self.pending.decision)
            pending = self.pending
            if answer == "yes":
                self.pending = None
                return self._execute(pending.tool, pending.args, pending.route, pending.text)
            if answer == "no":
                self.pending = None
                self.store.log(pending.text, pending.tool.name, pending.args, pending.tool.risk.value,
                               "cancelled", "user said no")
                return Response("cancelled", "Understood. I have cancelled it.")
            if not pending.reprompted:
                pending.reprompted = True
                return Response("confirm", "I need a clear answer. " + pending.decision.prompt,
                                tool=pending.tool.name, args=pending.args, challenge=pending.decision.challenge)
            self.pending = None
            self.store.log(pending.text, pending.tool.name, pending.args, pending.tool.risk.value,
                           "cancelled", "no clear answer")
            # fall through and treat this sentence as a new command

        match = _UNDO_RE.match(text)
        if match:
            count = 1
            if match.group(1):
                count = find_number(match.group(1)) or 1
            return self._undo(max(1, min(count, 10)))

        route = self.router.route(text)
        if route is None:
            route = self._ask_brain(text)
            if isinstance(route, Response):
                return route
        return self._propose(route, raw, confidence)

    # ------------------------------------------------------------ slow path
    def _ask_brain(self, text: str) -> Route | Response:
        reason = "no rule matched"
        if self.brain is not None and self.cfg["llm"]["enabled"]:
            if self.brain.available():
                try:
                    tool, args, reply = self.brain.choose(text)
                except Exception as error:
                    from .providers import ProviderError
                    if isinstance(error, ProviderError):     # wrong key, no credit, server stopped: say so
                        self.store.fail(text, f"provider: {error}")
                        return Response("error", str(error))
                    reason = f"model error: {error}"
                else:
                    if tool:
                        return Route(tool, args, source="llm")
                    if reply:                   # not a command: the model just answered
                        self.history += [{"role": "user", "content": text},
                                         {"role": "assistant", "content": reply}]
                        del self.history[:-8]
                        return Response("chat", reply)
                    reason = "model chose no tool"
            else:
                reason = "model not running"
        self.store.fail(text, reason)
        hints = self.router.suggestions(text)
        if hints:
            return Response("unknown", "I'm not sure what you meant. Did you mean: "
                            + " or ".join(f"\"{hint}\"" for hint in hints) + "?", data={"suggestions": hints})
        return Response("unknown", "I don't know how to do that yet.")

    # ------------------------------------------------------------ safety and execution
    def _propose(self, route: Route, raw: str, confidence: float) -> Response:
        tool = self.registry.get(route.tool)
        risk = tool.risk.value
        if not self.cfg.allowed(tool.permission):       # check before touching the system at all
            decision = self.safety.decide(tool, route.args, confidence)
            self.store.log(raw, tool.name, route.args, risk, "refused", decision.reason)
            return Response("refused", decision.reason, tool=tool.name)
        try:
            args = self.registry.validate(tool.name, route.args)
            if tool.resolve:
                args = self.registry.validate(tool.name, tool.resolve(args, self.ctx))
        except Clarify as question:
            return Response("clarify", str(question), tool=tool.name)
        except (ToolError, WinError) as error:
            self.store.log(raw, tool.name, route.args, risk, "error", str(error))
            if route.source == "llm":
                self.store.fail(raw, f"model gave bad arguments: {error}")
            return Response("error", str(error), tool=tool.name)

        decision = self.safety.decide(tool, args, confidence)
        if decision.action == "refuse":
            self.store.log(raw, tool.name, args, risk, "refused", decision.reason)
            return Response("refused", decision.reason, tool=tool.name, args=args)
        if self.cfg["dry_run"]:
            self.store.log(raw, tool.name, args, risk, "dry_run", tool.preview(args))
            return Response("done", "Dry run, nothing changed. I would ask: " + tool.preview(args),
                            tool=tool.name, args=args)
        if decision.action == "confirm":
            self.pending = Pending(tool, args, decision, route, raw)
            return Response("confirm", decision.prompt, tool=tool.name, args=args,
                            challenge=decision.challenge)
        return self._execute(tool, args, route, raw)

    def _execute(self, tool: Tool, args: dict, route: Route, raw: str) -> Response:
        risk = tool.risk.value
        # Check again at the moment of acting: permissions or folders may have changed since the prompt.
        recheck = self.safety.authorize_now(tool, args)
        if recheck.action == "refuse":
            self.store.log(raw, tool.name, args, risk, "refused", recheck.reason)
            return Response("refused", recheck.reason, tool=tool.name, args=args)
        self._state("working")
        try:
            result = tool.run(args, self.ctx)
        except (ToolError, WinError, OSError) as error:
            self.store.log(raw, tool.name, args, risk, "error", str(error))
            return Response("error", str(error), tool=tool.name, args=args)
        if tool.risk is Risk.DESTRUCTIVE:
            self.safety.destructive_done += 1
        self.store.log(raw, tool.name, args, risk, "done", result.message)
        if result.undo:
            self.store.push_undo(tool.name, result.message, result.undo)
        if route.source == "llm" and tool.risk is not Risk.DESTRUCTIVE and result.ok:
            self.store.learn(normalize(raw), tool.name, route.args)   # the fast path grows
        return Response("done", result.message, tool=tool.name, args=args, data=result.data)

    def _undo(self, count: int) -> Response:
        messages = []
        for _ in range(count):
            entry = self.store.last_undo()
            if not entry:
                break
            handler = UNDO.get(entry["payload"].get("kind"))
            if handler is None:
                self.store.mark_undone(entry["id"])
                continue
            try:
                self._state("working")
                message = handler(entry["payload"], self.ctx)
            except (ToolError, WinError, OSError) as error:
                self.store.log("undo", entry["tool"], entry["payload"], None, "error", str(error))
                messages.append(f"I couldn't undo \"{entry['label']}\": {error}")
                self.store.mark_undone(entry["id"])
                break
            self.store.mark_undone(entry["id"])
            self.store.log("undo", entry["tool"], entry["payload"], None, "undone", message)
            messages.append(message)
        if not messages:
            return Response("unknown", "There is nothing to undo.")
        return Response("done", " ".join(messages))

    # ------------------------------------------------------------ status for the UI
    def status(self) -> dict:
        pending = None
        if self.pending:
            pending = {"prompt": self.pending.decision.prompt, "challenge": self.pending.decision.challenge,
                       "tool": self.pending.tool.name}
        return {
            "permissions": dict(self.cfg["permissions"]),
            "file_roots": list(self.cfg["file_roots"]),
            "sandbox_dir": self.cfg["sandbox_dir"],
            "dry_run": bool(self.cfg["dry_run"]),
            "pending": pending,
            "llm": bool(self.brain and self.cfg["llm"]["enabled"] and self.brain.available()),
            "destructive_left": max(0, int(self.cfg["destructive_limit"]) - self.safety.destructive_done),
            "connectors": self.connectors.status(),
        }
