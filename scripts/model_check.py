"""Measure the real language model on requests the rules do not catch.

Nothing is executed: the model only chooses a tool and fills in its arguments, and this
script checks both. Needs Ollama running with the configured model.

    python -X utf8 scripts/model_check.py [model-name]

Two sets: TUNED was used while writing the prompt, HELD_OUT was written afterwards and
never used for tuning, so it is the fairer number.
"""
from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["ARES_HOME"] = tempfile.mkdtemp(prefix="ares-model-")

from ares.brain import Brain            # noqa: E402
from ares.config import Config          # noqa: E402
from ares.registry import ToolError     # noqa: E402
from ares.router import Router          # noqa: E402
from ares.textutil import normalize     # noqa: E402
from ares.tools import build_registry   # noqa: E402

ANY = lambda a: True                    # noqa: E731
low = lambda v: str(v).lower()          # noqa: E731

# (what the user says, acceptable tools, check on the arguments)
TUNED = [
    ("I need somewhere to keep my holiday photos", {"create_folder"}, lambda a: "holiday" in low(a.get("name"))),
    ("it's way too loud in here", {"set_volume", "mute"}, lambda a: a.get("delta", 0) < 0 or a.get("on") is True),
    ("my eyes hurt, the screen is glaring", {"set_brightness", "set_theme"}, lambda a: a.get("delta", 0) < 0 or a.get("mode") == "dark"),
    ("get rid of old.txt", {"delete_files"}, lambda a: a.get("paths") == ["old.txt"]),
    ("what do I have going on tomorrow", {"calendar_read"}, lambda a: a.get("day") == "tomorrow"),
    ("I want to browse the internet", {"open_app"}, lambda a: low(a.get("app")) in ("chrome", "edge", "browser", "firefox", "google chrome", "microsoft edge")),
    ("wake me up in 20 minutes", {"reminder"}, lambda a: a.get("seconds") == 1200),
    ("I wonder what the weather in Hyderabad is like, find out online", {"web_search"}, lambda a: "hyderabad" in low(a.get("query"))),
    ("hide all these windows", {"show_desktop"}, ANY),
    ("I'm done with this window", {"close_window"}, ANY),
    ("save a picture of my screen", {"screenshot"}, ANY),
    ("the letters are too small to read", {"set_font_size"}, ANY),
    ("I prefer a darker look at night", {"set_theme"}, lambda a: a.get("mode") == "dark"),
    ("jot down that the rent is due on the fifth", {"create_file"}, lambda a: "rent" in low(a.get("text")) and "jot" not in low(a.get("text"))),
    ("call this document final draft instead", {"rename_file"}, lambda a: a.get("path") == "@selected" and "final draft" in low(a.get("new_name"))),
    ("put report.txt on my desktop", {"move_file"}, lambda a: a.get("path") == "report.txt" and "desktop" in low(a.get("dest"))),
    ("tell me what notes.txt says", {"read_file"}, lambda a: a.get("path") == "notes.txt"),
    ("let me see my pictures", {"open_folder"}, lambda a: "picture" in low(a.get("folder"))),
    ("I'd like a simple website for tracking my tasks", {"build_project"}, lambda a: "task" in low(a.get("description"))),
    ("silence the laptop", {"mute", "set_volume"}, lambda a: a.get("on") is True or a.get("level") == 0),
    ("what's the hour", {"clock"}, ANY),
    ("take me to the wikipedia website", {"open_url"}, lambda a: "wikipedia" in low(a.get("url"))),
    ("tell me a joke", {"none"}, ANY),
    ("what is the capital of France", {"none"}, ANY),
    ("how are you today", {"none"}, ANY),
    ("mujhe calculator chahiye", {"open_app"}, lambda a: "calc" in low(a.get("app"))),
    ("awaaz thoda zyada hai", {"set_volume"}, lambda a: a.get("delta", 0) < 0),
    ("naaku notepad kavali", {"open_app"}, lambda a: "notepad" in low(a.get("app"))),
    ("screen chala bright ga undi", {"set_brightness"}, lambda a: a.get("delta", 0) < 0),
    ("kal subah 9 baje doctor ke paas jaana hai, calendar mein daal do", {"calendar_create"},
     lambda a: low(a.get("start")).endswith("t09:00") and low(a.get("start"))[:4] == time.strftime("%Y")),
]

HELD_OUT = [
    ("I can barely hear the video", {"set_volume"}, lambda a: a.get("delta", 0) > 0),
    ("it's getting dark in here, I can't see the screen", {"set_brightness"}, lambda a: a.get("delta", 0) > 0),
    ("throw away budget.xlsx", {"delete_files"}, lambda a: a.get("paths") == ["budget.xlsx"]),
    ("I should do some sums", {"open_app"}, lambda a: "calc" in low(a.get("app"))),
    ("nudge me in half an hour about the laundry", {"reminder"}, lambda a: a.get("seconds") == 1800 and "laundry" in low(a.get("text"))),
    ("am I free tomorrow", {"calendar_read"}, lambda a: a.get("day") == "tomorrow"),
    ("pop over to github", {"open_url", "web_search"}, lambda a: "github" in low(a.get("url") or a.get("query"))),
    ("give this file the name invoice march", {"rename_file"}, lambda a: a.get("path") == "@selected" and "invoice march" in low(a.get("new_name"))),
    ("drop summary.docx into my documents", {"move_file"}, lambda a: a.get("path") == "summary.docx" and "document" in low(a.get("dest"))),
    ("I need a page where I can keep quick notes", {"build_project"}, lambda a: "note" in low(a.get("description"))),
    ("who wrote Hamlet", {"none"}, ANY),
    ("thank you, that's all", {"none"}, ANY),
    ("mera downloads dikha do na", {"open_folder"}, lambda a: "download" in low(a.get("folder"))),
    ("light mode pettu", {"set_theme"}, lambda a: a.get("mode") == "light"),
    ("idi chala chinnaga undi, aksharalu peddaga cheyyi", {"set_font_size"}, ANY),
]


def run(name, cases, brain, registry, router):
    print(f"\n=== {name} ===")
    times, tool_right, all_right, total = [], 0, 0, 0
    for phrase, accept, check in cases:
        text = normalize(phrase)
        if router.route(text) is not None:
            print(f"SKIP  {phrase!r} (a rule already handles it)")
            continue
        total += 1
        brain._turns = []                       # every case stands alone
        start = time.time()
        try:
            tool, args, reply = brain.choose(text)
        except Exception as error:
            times.append(time.time() - start)
            print(f"FAIL  {phrase!r}: {error}")
            continue
        took = time.time() - start
        times.append(took)
        chosen = tool or "none"
        ok_tool = chosen in accept
        ok_args = False
        if ok_tool:
            try:
                if tool:
                    registry.validate(tool, args)
                ok_args = bool(check(args))
            except (ToolError, Exception):
                ok_args = False
        tool_right += ok_tool
        all_right += ok_tool and ok_args
        mark = "PASS" if ok_tool and ok_args else "PART" if ok_tool else "FAIL"
        shown = args if tool else repr(reply[:70])
        print(f"{mark}  {took:5.1f} s  {phrase!r}\n      -> {chosen} {shown}")
    times.sort()
    print(f"{name}: right tool {tool_right} of {total} ({100 * tool_right / total:.0f}%), "
          f"right tool and details {all_right} of {total} ({100 * all_right / total:.0f}%), "
          f"median {statistics.median(times):.1f} s, slowest {times[-1]:.1f} s")


def main() -> int:
    cfg = Config()
    if len(sys.argv) > 1:
        cfg["llm"]["model"] = sys.argv[1]
    registry = build_registry()
    brain = Brain(cfg, registry)
    if not brain.available():
        print("Ollama is not answering on", cfg["llm"]["url"])
        return 2
    print("model:", cfg["llm"]["model"], "| system prompt about", len(brain._system) // 4, "tokens")
    start = time.time()
    brain.warm()
    print(f"warm-up (load the model and cache the prompt): {time.time() - start:.1f} s")
    router = Router(registry)
    run("TUNED", TUNED, brain, registry, router)
    run("HELD_OUT", HELD_OUT, brain, registry, router)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
