"""Apps and windows: open_app, close_window, show_desktop."""
from __future__ import annotations

import os
import subprocess

from .. import winutil
from ..registry import Clarify, Registry, Result, Risk, Tool, ToolError
from . import undo_handler

# Spoken name -> what Windows should start. "menu:" means look it up in the Start menu.
ALIASES = {
    "chrome": "chrome", "google chrome": "chrome", "notepad": "notepad", "calculator": "calc",
    "calc": "calc", "edge": "msedge", "microsoft edge": "msedge", "file explorer": "explorer",
    "explorer": "explorer", "files": "explorer", "paint": "mspaint", "word": "winword",
    "excel": "excel", "powerpoint": "powerpnt", "settings": "ms-settings:", "terminal": "wt",
    "command prompt": "cmd", "cmd": "cmd", "powershell": "powershell", "task manager": "taskmgr",
    "vs code": "menu:Visual Studio Code", "vscode": "menu:Visual Studio Code",
    "visual studio code": "menu:Visual Studio Code", "code": "menu:Visual Studio Code",
    "my editor": "menu:Visual Studio Code", "camera": "microsoft.windows.camera:",
    "store": "ms-windows-store:", "snipping tool": "snippingtool", "firefox": "firefox",
    "brave": "brave", "spotify": "menu:Spotify", "whatsapp": "menu:WhatsApp",
}

_START_APPS = r"""
$q = [WildcardPattern]::Escape($env:ARES_APP)
$apps = @(Get-StartApps | Where-Object { $_.Name -like "*$q*" })
$exact = @($apps | Where-Object { $_.Name -eq $env:ARES_APP })
if ($exact.Count -gt 0) { $pick = $exact[0] }
elseif ($apps.Count -gt 0) { $pick = ($apps | Sort-Object { $_.Name.Length })[0] }
if ($pick) { "$($pick.Name)`t$($pick.AppID)" }
"""


def _start_menu(name: str) -> tuple[str, str] | None:
    try:
        out = winutil.ps(_START_APPS, {"ARES_APP": name}, timeout=20)
    except winutil.WinError:
        return None
    if "\t" not in out:
        return None
    found, app_id = out.splitlines()[0].split("\t", 1)
    return found, app_id


def _launch_menu(name: str) -> str | None:
    hit = _start_menu(name)
    if not hit:
        return None
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + hit[1]])
    return hit[0]


def _open_app(args, ctx) -> Result:
    spoken = args["app"].strip()
    key = spoken.lower()
    aliases = dict(ALIASES)
    aliases.update({k.lower(): v for k, v in ctx.cfg["app_aliases"].items()})
    target = aliases.get(key)
    if target and not target.startswith("menu:"):
        try:
            os.startfile(target)
            return Result(True, f"Opening {spoken}.")
        except OSError:
            pass
    lookup = target[5:] if target and target.startswith("menu:") else spoken
    found = _launch_menu(lookup)
    if found:
        return Result(True, f"Opening {found}.")
    raise ToolError(f"{spoken} does not appear to be installed. Say \"install {spoken}\" if you would like me to install it.")


def _resolve_window(args, ctx) -> dict:
    window = ctx.desk.target_window()
    if not window:
        raise Clarify("I can't tell which window you mean. Click it first, then ask again.")
    return {"hwnd": window[0], "title": window[1]}


def _close_window(args, ctx) -> Result:
    if not winutil.window_exists(args["hwnd"]):
        raise ToolError("That window is already closed.")
    winutil.close_window(args["hwnd"])
    return Result(True, f"I have closed {args['title']}.")


def _show_desktop(args, ctx) -> Result:
    winutil.ps("(New-Object -ComObject Shell.Application).MinimizeAll()")
    return Result(True, "All windows minimised.", undo={"kind": "restore_windows"})


@undo_handler("restore_windows")
def _restore_windows(payload, ctx) -> str:
    winutil.ps("(New-Object -ComObject Shell.Application).UndoMinimizeALL()")
    return "Windows restored."


def _winget_find(name: str) -> tuple[str, str] | None:
    """The best winget package for a spoken app name: (id, display name)."""
    import shutil
    winget = shutil.which("winget")
    if not winget:
        return None
    done = subprocess.run([winget, "search", "--name", name, "--source", "winget", "--accept-source-agreements",
                           "--disable-interactivity"], capture_output=True, timeout=240, creationflags=0x08000000)
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    header = next((i for i, line in enumerate(lines) if line.lstrip().startswith("Name") and " Id " in line), None)
    if header is None:
        return None
    id_col = lines[header].index(" Id ") + 1
    for line in lines[header + 2:]:
        if len(line) > id_col and line[id_col:].split():
            return line[id_col:].split()[0], line[:id_col].strip()
    return None


def _resolve_install(args, ctx) -> dict:
    found = _winget_find(args["app"].strip())
    if not found:
        raise Clarify(f"I could not find {args['app']} in the Windows package catalogue.")
    return {"app": args["app"], "package": found[0], "title": found[1]}


def _install(args, ctx) -> Result:
    import shutil
    done = subprocess.run([shutil.which("winget"), "install", "-e", "--id", args["package"], "--silent", "--source", "winget",
                           "--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity"],
                          capture_output=True, timeout=1800, creationflags=0x08000000)
    if done.returncode != 0:
        tail = done.stdout.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no details"]
        raise ToolError(f"The installation did not complete: {tail[0][:140]}")
    return Result(True, f"{args.get('title') or args['app']} has been installed. Say \"open {args['app']}\" to start it.")


def register(registry: Registry) -> None:
    registry.register(Tool(
        name="install_app", description="Install an app from the Windows package catalogue (winget)",
        risk=Risk.DESTRUCTIVE, permission="apps", run=_install, resolve=_resolve_install,
        preview=lambda a: f"Install {a.get('title') or a['app']} ({a.get('package', '')}) from the Windows package catalogue?",
        params={"app": {"type": "string", "maxLength": 60}, "package": {"type": "string", "maxLength": 120},
                "title": {"type": "string", "maxLength": 120}},
        required=("app",), internal=("package", "title"),
        examples=("install vlc", "install zoom")))
    registry.register(Tool(
        name="open_app", description="Open an installed application by name",
        risk=Risk.READ_ONLY, permission="apps", run=_open_app,
        preview=lambda a: f"Open {a['app']}?",
        params={"app": {"type": "string", "maxLength": 60}}, required=("app",),
        examples=("Open Chrome", "Open Notepad", "launch calculator", "chrome kholo")))
    registry.register(Tool(
        name="close_window", description="Close the window that is in front",
        risk=Risk.REVERSIBLE, permission="apps", run=_close_window, resolve=_resolve_window,
        preview=lambda a: f"Close the window \"{a.get('title', '')}\"? Unsaved work in it may be lost.",
        params={"hwnd": {"type": "integer"}, "title": {"type": "string"}}, internal=("hwnd", "title"),
        examples=("Close this window",)))
    registry.register(Tool(
        name="show_desktop", description="Minimise every window to show the desktop",
        risk=Risk.REVERSIBLE, permission="apps", run=_show_desktop,
        preview=lambda a: "Minimise all windows?",
        examples=("Minimise everything", "show desktop")))
