"""Files: open_folder, read_file, create_folder, create_file, move_file, rename_file, delete_files.

Every path is turned into an absolute path by a resolve step, then the safety
layer checks it is inside an allowed folder before anything runs.
"""
from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from .. import winutil
from ..registry import Clarify, Registry, Result, Risk, Tool, ToolError
from ..router import LAST, SELECTED
from ..safety import inside
from . import undo_handler

TEXT_EXT = {".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".html", ".css", ".xml",
            ".yaml", ".yml", ".ini", ".toml", ".bat", ".ps1", ".java", ".c", ".cpp", ".h"}
_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}
MAX_ITEMS = 5000


def clean_name(name: str) -> str:
    name = name.strip().strip(".").strip()
    if not name or len(name) > 120 or _BAD_NAME.search(name) or name.split(".")[0].lower() in _RESERVED:
        raise ToolError(f"\"{name}\" is not a valid file or folder name.")
    return name


def unique(path: Path) -> Path:
    """Never overwrite: add (2), (3)... when the name is taken."""
    if not path.exists():
        return path
    for n in range(2, 1000):
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise ToolError("Too many files with that name.")


def resolve_folder(name: str, ctx) -> Path:
    raw = name.strip()
    if winutil.folder_key(raw):
        return winutil.known_folder(raw)
    path = Path(raw)
    if path.is_absolute():
        return path
    key = raw.lower().removesuffix(" folder").strip()
    matches = []
    for root in ctx.cfg.roots():
        if root.name.lower() == key:
            matches.append(root)
        try:
            matches += [child for child in root.iterdir() if child.is_dir() and child.name.lower() == key]
        except OSError:
            continue
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise Clarify(f"I couldn't find a folder called {raw} in your allowed folders.")
    raise Clarify(f"I found {len(matches)} folders called {raw}. Open the one you mean and ask again.")


def default_parent(ctx) -> Path:
    roots = ctx.cfg.roots()
    if not roots:
        raise Clarify("No folders are allowed yet. Choose folders on the permission screen first.")
    for candidate in (ctx.desk.front_folder(), ctx.desk.last_folder):
        if candidate and inside(Path(candidate), roots) and Path(candidate).is_dir():
            return Path(candidate)
    documents = winutil.known_folder("documents")
    return documents if inside(documents, roots) else roots[0]


def find_files(ref: str, ctx) -> list[str]:
    if ref in (SELECTED, LAST):
        last = ctx.desk.last_file if ctx.desk.last_file and Path(ctx.desk.last_file).exists() else None
        if ref == LAST and last:
            return [last]
        selected = ctx.desk.selected_files()
        if selected:
            return selected
        if last:
            return [last]
        raise Clarify("Which file? Select it in File Explorer, or say its name.")
    path = Path(ref)
    if path.is_absolute():
        if not path.exists():
            raise Clarify(f"I couldn't find {ref}.")
        return [str(path)]
    wanted = ref.strip().lower()
    places = []
    for candidate in (ctx.desk.last_folder, *map(str, ctx.cfg.roots())):
        if candidate and candidate not in places:
            places.append(candidate)
    matches: list[str] = []
    for place in places:
        try:
            children = list(Path(place).iterdir())
        except OSError:
            continue
        for child in children:
            if child.name.lower() == wanted or child.stem.lower() == wanted:
                if str(child) not in matches:
                    matches.append(str(child))
        if matches:
            break
    if not matches:
        raise Clarify(f"I couldn't find a file called {ref} in your allowed folders.")
    if len(matches) > 1:
        names = ", ".join(Path(m).name for m in matches[:4])
        raise Clarify(f"I found {len(matches)} matches for {ref}: {names}. Say the full name.")
    return matches


def _one(ref: str, ctx) -> str:
    found = find_files(ref, ctx)
    if len(found) != 1:
        raise Clarify(f"{len(found)} files are selected. Select just one and ask again.")
    return found[0]


# ---------------------------------------------------------------- open / read
def _resolve_open(args, ctx):
    return {"folder": str(resolve_folder(args["folder"], ctx))}


def _open_folder(args, ctx) -> Result:
    path = Path(args["folder"])
    if not path.is_dir():
        raise ToolError(f"{path} is not a folder.")
    os.startfile(str(path))
    ctx.desk.last_folder = str(path)
    return Result(True, f"Showing {path.name}.")


def _resolve_path(args, ctx):
    return {**args, "path": _one(args["path"], ctx)}


def _read_file(args, ctx) -> Result:
    path = Path(args["path"])
    if not path.is_file():
        raise ToolError(f"{path.name} is not a file.")
    if path.suffix.lower() not in TEXT_EXT:
        raise ToolError(f"I can only read plain text files so far, and {path.name} is not one.")
    if path.stat().st_size > 1_000_000:
        raise ToolError(f"{path.name} is too large to read aloud.")
    text = path.read_text(encoding="utf-8", errors="replace")
    ctx.desk.last_file = str(path)
    snippet = text[:1500].strip()
    more = " (There is more.)" if len(text) > 1500 else ""
    # The content is returned as data for the user. It is never fed back into the router or the model.
    return Result(True, f"{path.name} says: {snippet}{more}" if snippet else f"{path.name} is empty.",
                  data={"path": str(path), "content": text[:20000]})


# ---------------------------------------------------------------- create
def _resolve_parent(args, ctx):
    parent = resolve_folder(args["parent"], ctx) if args.get("parent") else default_parent(ctx)
    return {**args, "parent": str(parent)}


def _create_folder(args, ctx) -> Result:
    target = unique(Path(args["parent"]) / clean_name(args["name"]))
    target.mkdir(parents=False)
    ctx.desk.last_folder = str(target)
    return Result(True, f"Created the folder {target.name} in {target.parent.name}.",
                  undo={"kind": "recycle", "paths": [str(target)]})


def _note_name(args) -> str:
    name = args.get("name") or f"Note {datetime.now():%Y-%m-%d %H%M}"
    name = clean_name(name)
    if Path(name).suffix.lower() not in (".txt", ".md"):
        name += ".txt"
    return name


def _create_file(args, ctx) -> Result:
    target = unique(Path(args["parent"]) / _note_name(args))
    target.write_text(args.get("text", ""), encoding="utf-8")
    ctx.desk.last_file = str(target)
    return Result(True, f"Created {target.name} in {target.parent.name}.",
                  undo={"kind": "recycle", "paths": [str(target)]})


@undo_handler("recycle")
def _undo_create(payload, ctx) -> str:
    existing = [p for p in payload["paths"] if Path(p).exists()]
    winutil.recycle(existing)
    return f"Moved {len(existing)} item(s) to the Recycle Bin."


# ---------------------------------------------------------------- move / rename
def _resolve_move(args, ctx):
    return {"path": _one(args["path"], ctx), "dest": str(resolve_folder(args["dest"], ctx))}


def _move_file(args, ctx) -> Result:
    source, folder = Path(args["path"]), Path(args["dest"])
    if not source.exists():
        raise ToolError(f"{source.name} no longer exists.")
    if not folder.is_dir():
        raise ToolError(f"{folder} is not a folder.")
    if source.parent.resolve() == folder.resolve():
        raise ToolError(f"{source.name} is already in {folder.name}.")
    target = unique(folder / source.name)
    shutil.move(str(source), str(target))
    ctx.desk.last_file = str(target)
    return Result(True, f"Moved {source.name} to {folder.name}.",
                  undo={"kind": "move_back", "from": str(target), "to": str(source)})


def _rename_file(args, ctx) -> Result:
    source = Path(args["path"])
    if not source.exists():
        raise ToolError(f"{source.name} no longer exists.")
    new_name = clean_name(args["new_name"])
    if source.is_file() and not Path(new_name).suffix:
        new_name += source.suffix
    target = source.with_name(new_name)
    if target.exists():
        raise ToolError(f"There is already something called {new_name} there.")
    source.rename(target)
    ctx.desk.last_file = str(target)
    return Result(True, f"Renamed {source.name} to {target.name}.",
                  undo={"kind": "move_back", "from": str(target), "to": str(source)})


@undo_handler("move_back")
def _undo_move(payload, ctx) -> str:
    source, target = Path(payload["from"]), Path(payload["to"])
    if not source.exists():
        raise ToolError(f"{source.name} is no longer where I put it.")
    if target.exists():
        raise ToolError(f"Something else is now at {target}.")
    shutil.move(str(source), str(target))
    ctx.desk.last_file = str(target)
    return f"Put {target.name} back."


# ---------------------------------------------------------------- delete
def _resolve_delete(args, ctx):
    if args.get("folder"):
        folder = resolve_folder(args["folder"], ctx)
        if not folder.is_dir():
            raise Clarify(f"{folder} is not a folder.")
        items = sorted(str(child) for child in folder.iterdir())
        if not items:
            raise Clarify(f"{folder.name} is already empty.")
        if len(items) > MAX_ITEMS:
            raise Clarify(f"{folder.name} has more than {MAX_ITEMS} items. That is too many for one command.")
        return {"paths": items, "folder": str(folder)}
    paths: list[str] = []
    for ref in args.get("paths") or []:
        for found in find_files(ref, ctx):
            if found not in paths:
                paths.append(found)
    if not paths:
        raise Clarify("Which file should I delete?")
    return {"paths": paths}


def _delete_preview(args) -> str:
    paths = args.get("paths") or []
    if len(paths) == 1:
        return f"Move {Path(paths[0]).name} to the Recycle Bin?"
    where = Path(args["folder"]).name if args.get("folder") else Path(paths[0]).parent.name if paths else ""
    return f"Move {len(paths)} items from {where} to the Recycle Bin?"


def _delete_files(args, ctx) -> Result:
    roots = [os.path.normcase(str(root)) for root in ctx.cfg.roots()]
    existing = []
    for raw in args["paths"]:
        if os.path.normcase(str(Path(raw).resolve())) in roots:
            raise ToolError("I won't delete an allowed folder itself.")
        if Path(raw).exists():
            existing.append(raw)
    if not existing:
        raise ToolError("Those items no longer exist.")
    if ctx.cancel.is_set():
        raise ToolError("Stopped before deleting anything.")
    winutil.recycle(existing)
    count = len(existing)
    label = Path(existing[0]).name if count == 1 else f"{count} items"
    return Result(True, f"Moved {label} to the Recycle Bin. Say \"undo\" to bring them back.",
                  undo={"kind": "restore", "paths": existing})


@undo_handler("restore")
def _undo_delete(payload, ctx) -> str:
    restored = winutil.restore_from_recycle(payload["paths"])
    total = len(payload["paths"])
    if restored == 0:
        raise ToolError("I couldn't restore them. Look in the Recycle Bin.")
    return f"Restored {restored} of {total} item(s) from the Recycle Bin."


def register(registry: Registry) -> None:
    text = {"type": "string", "maxLength": 400}
    registry.register(Tool(
        name="open_folder", description="Show a folder such as Downloads or Documents in File Explorer",
        risk=Risk.READ_ONLY, permission="files", run=_open_folder, resolve=_resolve_open,
        preview=lambda a: f"Show the folder {Path(a['folder']).name}?",
        params={"folder": text}, required=("folder",), path_params=("folder",),
        examples=("Show my downloads folder", "open documents", "downloads folder kholo")))
    registry.register(Tool(
        name="read_file", description="Read a text file aloud",
        risk=Risk.READ_ONLY, permission="files", run=_read_file, resolve=_resolve_path,
        preview=lambda a: f"Read {Path(a['path']).name}?",
        params={"path": text}, required=("path",), path_params=("path",),
        examples=("Read this file", "read notes.txt")))
    registry.register(Tool(
        name="create_folder", description="Create a new empty folder",
        risk=Risk.REVERSIBLE, permission="files", run=_create_folder, resolve=_resolve_parent,
        preview=lambda a: f"Create a folder called {a['name']} in {Path(a['parent']).name}?",
        params={"name": {"type": "string", "maxLength": 120}, "parent": text},
        required=("name",), path_params=("parent",),
        examples=("Create a folder called Project", "make a new folder named Taxes in documents")))
    registry.register(Tool(
        name="create_file", description="Create a text note, optionally with some text in it",
        risk=Risk.REVERSIBLE, permission="files", run=_create_file, resolve=_resolve_parent,
        preview=lambda a: f"Create the note {_note_name(a)} in {Path(a['parent']).name}?",
        params={"name": {"type": "string", "maxLength": 120}, "text": {"type": "string", "maxLength": 2000},
                "parent": text},
        path_params=("parent",),
        examples=("Create a note", "write a note saying buy milk")))
    registry.register(Tool(
        name="move_file", description="Move a file into another folder",
        risk=Risk.REVERSIBLE, permission="files", run=_move_file, resolve=_resolve_move,
        preview=lambda a: f"Move {Path(a['path']).name} to {Path(a['dest']).name}?",
        params={"path": text, "dest": text}, required=("path", "dest"), path_params=("path", "dest"),
        examples=("Move this file to Documents", "move report.txt to desktop")))
    registry.register(Tool(
        name="rename_file", description="Give a file or folder a new name",
        risk=Risk.REVERSIBLE, permission="files", run=_rename_file, resolve=_resolve_path,
        preview=lambda a: f"Rename {Path(a['path']).name} to {a['new_name']}?",
        params={"path": text, "new_name": {"type": "string", "maxLength": 120}},
        required=("path", "new_name"), path_params=("path",),
        examples=("Rename it to report", "rename this file to final")))
    registry.register(Tool(
        name="delete_files",
        description="Move files to the Recycle Bin, or everything inside a folder when 'folder' is given",
        risk=Risk.DESTRUCTIVE, permission="files", run=_delete_files, resolve=_resolve_delete,
        preview=_delete_preview, count=lambda a: len(a.get("paths") or []),
        params={"paths": {"type": "array", "items": text}, "folder": text},
        path_params=("paths", "folder"),
        examples=("Delete this file", "Empty the downloads folder", "delete old.txt", "ye file hatao")))
