"""A stopwatch: start it, ask how long, stop it. (Countdowns are the built-in reminder: "remind me in 5 minutes".)"""
from __future__ import annotations

import time

CONNECTOR = {
    "name": "timer",
    "title": "Stopwatch",
    "description": "Start a stopwatch, ask how long it has run, and stop it.",
    "note": "For a countdown, say \"remind me in 5 minutes\".",
}


def spoken(seconds: float) -> str:
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{n} {unit}{'s' if n != 1 else ''}" for n, unit in ((hours, "hour"), (minutes, "minute"), (secs, "second")) if n]
    return " ".join(parts) or "less than a second"


def register(api) -> None:
    clock = {"start": None}

    def start(args, ctx):
        clock["start"] = time.monotonic()
        return api.ok("Stopwatch started.")

    def read(args, ctx):
        if clock["start"] is None:
            return api.ok("The stopwatch isn't running.")
        return api.ok(f"{spoken(time.monotonic() - clock['start'])}.")

    def stop(args, ctx):
        if clock["start"] is None:
            return api.ok("The stopwatch isn't running.")
        took, clock["start"] = time.monotonic() - clock["start"], None
        return api.ok(f"Stopped at {spoken(took)}.")

    api.tool(name="stopwatch_start", description="Start the stopwatch", risk="read_only", permission=None, run=start,
             preview=lambda a: "Start the stopwatch?", examples=("start a stopwatch", "start timing"))
    api.tool(name="stopwatch_read", description="Say how long the stopwatch has been running", risk="read_only",
             permission=None, run=read, preview=lambda a: "Read the stopwatch?", examples=("how long has it been",))
    api.tool(name="stopwatch_stop", description="Stop the stopwatch and say the time", risk="read_only",
             permission=None, run=stop, preview=lambda a: "Stop the stopwatch?", examples=("stop the stopwatch",))
