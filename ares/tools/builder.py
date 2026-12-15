"""Builder: create a small project from a local template inside the sandbox folder.

Templates come first, so this works with no language model. An optional coding
agent command can then run inside the project folder. The "sandbox" is a folder
check; it does not isolate an external agent from the rest of the system.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import time
import webbrowser
from pathlib import Path

from ..registry import Clarify, Registry, Result, Risk, Tool, ToolError
from ..safety import inside
from . import undo_handler

_STYLE = """*{box-sizing:border-box}body{font-family:system-ui,sans-serif;max-width:560px;margin:40px auto;padding:0 16px;
background:#f6f7f9;color:#1c1f26}h1{font-size:1.6rem}form{display:flex;gap:8px}input[type=text],textarea{flex:1;
padding:10px;border:1px solid #c5cad3;border-radius:8px;font:inherit}button{padding:10px 14px;border:0;
border-radius:8px;background:#2f5bea;color:#fff;font:inherit;cursor:pointer}ul{list-style:none;padding:0}
li{display:flex;align-items:center;gap:10px;padding:10px;margin-top:8px;background:#fff;border-radius:8px}
li.done span{text-decoration:line-through;color:#8a909c}li span{flex:1}li button{background:#e5484d}
"""

_TODO_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><link rel="stylesheet" href="style.css"></head>
<body><h1>{title}</h1>
<form id="add"><input type="text" id="text" placeholder="What needs doing?" autocomplete="off" required>
<button>Add</button></form>
<ul id="list"></ul><p id="count"></p>
<script src="app.js"></script></body></html>
"""

_TODO_JS = """const KEY = 'ares-todo';
let items = JSON.parse(localStorage.getItem(KEY) || '[]');
const list = document.getElementById('list');
function save() { localStorage.setItem(KEY, JSON.stringify(items)); }
function render() {
  list.textContent = '';
  items.forEach((item, index) => {
    const li = document.createElement('li');
    if (item.done) li.className = 'done';
    const box = document.createElement('input');
    box.type = 'checkbox'; box.checked = item.done;
    box.onchange = () => { item.done = box.checked; save(); render(); };
    const span = document.createElement('span');
    span.textContent = item.text;
    const del = document.createElement('button');
    del.textContent = 'Delete';
    del.onclick = () => { items.splice(index, 1); save(); render(); };
    li.append(box, span, del);
    list.append(li);
  });
  const left = items.filter(i => !i.done).length;
  document.getElementById('count').textContent = left + ' left of ' + items.length;
}
document.getElementById('add').onsubmit = (event) => {
  event.preventDefault();
  const input = document.getElementById('text');
  const text = input.value.trim();
  if (text) { items.push({ text, done: false }); save(); render(); }
  input.value = '';
};
render();
"""

_NOTES_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><link rel="stylesheet" href="style.css"></head>
<body><h1>{title}</h1>
<textarea id="note" rows="16" style="width:100%" placeholder="Type here. It saves as you type."></textarea>
<p id="status"></p>
<script src="app.js"></script></body></html>
"""

_NOTES_JS = """const KEY = 'ares-notes';
const note = document.getElementById('note');
note.value = localStorage.getItem(KEY) || '';
note.oninput = () => {
  localStorage.setItem(KEY, note.value);
  document.getElementById('status').textContent = 'Saved ' + new Date().toLocaleTimeString();
};
"""

_BLANK_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><link rel="stylesheet" href="style.css"></head>
<body><h1>{title}</h1><p>This page was created by ARES. Edit index.html to make it yours.</p>
<script src="app.js"></script></body></html>
"""

TEMPLATES = {
    "todo": {"index.html": _TODO_HTML, "style.css": _STYLE, "app.js": _TODO_JS},
    "notes": {"index.html": _NOTES_HTML, "style.css": _STYLE, "app.js": _NOTES_JS},
    "blank": {"index.html": _BLANK_HTML, "style.css": _STYLE, "app.js": "// your code here\n"},
}


def pick_template(description: str) -> str:
    low = description.lower()
    if re.search(r"to-?\s?do|task|checklist", low):
        return "todo"
    if re.search(r"note|journal|diary", low):
        return "notes"
    return "blank"


def slug(description: str) -> str:
    words = re.findall(r"[a-z0-9]+", description.lower())[:5]
    return "-".join(words) or "project"


def _git(folder: Path, *args: str) -> bool:
    if not shutil.which("git"):
        return False
    done = subprocess.run(["git", "-c", "user.name=ARES", "-c", "user.email=ares@localhost", *args],
                          cwd=str(folder), capture_output=True, creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0)
    return done.returncode == 0


def _resolve(args, ctx):
    sandbox = ctx.cfg.sandbox()
    if not sandbox:
        raise Clarify("No sandbox folder is set. Choose one on the permission screen first.")
    return {"description": args["description"], "folder": str(sandbox / slug(args["description"]))}


def _run_agent(folder: Path, description: str, ctx) -> str:
    if not ctx.cfg["builder"].get("agent_enabled", False):
        return ""
    command = list(ctx.cfg["builder"].get("agent_cmd") or [])
    if not command:
        return ""
    command = [part.replace("{prompt}", description) for part in command]
    try:
        process = subprocess.Popen(command, cwd=str(folder), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return " The coding agent could not be started."
    deadline = time.time() + float(ctx.cfg["builder"].get("agent_timeout", 600))
    while process.poll() is None:
        if ctx.cancel.is_set() or time.time() > deadline:
            process.kill()
            return " The coding agent was stopped."
        time.sleep(0.3)
    _git(folder, "add", "-A")
    _git(folder, "commit", "-m", "Coding agent changes")
    return " The coding agent finished."


def _build(args, ctx) -> Result:
    sandbox = ctx.cfg.sandbox()
    if not sandbox:
        raise ToolError("No sandbox folder is set.")
    folder = Path(args["folder"])
    if not inside(folder, [sandbox]) or folder.resolve() == sandbox.resolve():
        raise ToolError("The project folder must be inside the sandbox folder.")
    base, n = folder, 2
    while folder.exists():
        folder = base.with_name(f"{base.name}-{n}")
        n += 1
    description = args["description"]
    template = pick_template(description)
    title = description.strip().title()
    folder.mkdir(parents=True)
    for name, body in TEMPLATES[template].items():
        (folder / name).write_text(body.replace("{title}", title), encoding="utf-8")
    (folder / "README.md").write_text(f"# {title}\n\nCreated by ARES from the '{template}' template.\n"
                                      f"Open index.html in a browser to run it.\n", encoding="utf-8")
    committed = _git(folder, "init", "-q") and _git(folder, "add", "-A") and \
        _git(folder, "commit", "-q", "-m", f"Create {title} from the {template} template")
    extra = _run_agent(folder, description, ctx)
    if ctx.cfg.allowed("browser"):
        webbrowser.open((folder / "index.html").as_uri())
    ctx.desk.last_folder = str(folder)
    note = "" if template != "blank" else " I had no matching template, so it is a blank starting page."
    saved = " Each step is saved in git." if committed else ""
    return Result(True, f"Built {title} in {folder.name}.{note}{saved}{extra}",
                  undo={"kind": "recycle", "paths": [str(folder)]}, data={"path": str(folder)})


def register(registry: Registry) -> None:
    registry.register(Tool(
        name="build_project", description="Build a small web project (to-do app, notes app, web page) in the sandbox folder",
        risk=Risk.DESTRUCTIVE, permission="builder", run=_build, resolve=_resolve,
        preview=lambda a: f"Build \"{a['description']}\" in the sandbox folder {Path(a.get('folder', '')).name}?",
        params={"description": {"type": "string", "maxLength": 300}, "folder": {"type": "string", "maxLength": 400}},
        required=("description",), internal=("folder",),
        examples=("Build me a to-do web app", "make a notes app")))
