"""Start ARES as a desktop app: its own window, one copy at a time, optional start at sign-in.

    pythonw -m ares.desktop               start ARES (or bring up its window if it is running)
    pythonw -m ares.desktop --background  start without a window (used at sign-in)
    python  -m ares.desktop --quit        stop a running ARES (used by the uninstaller)

The window is Microsoft Edge in app mode, which every Windows 10 and 11 laptop has, so no
extra browser engine is downloaded. If Edge is missing, the default browser is used.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

_EDGE_PATHS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def _address(port: int) -> str:
    return f"http://127.0.0.1:{port}/"


def _token(port: int, timeout: float = 0.8) -> str | None:
    """The session token of an ARES already running on this port, or None if nothing answers."""
    try:
        with urllib.request.urlopen(_address(port), timeout=timeout) as reply:
            page = reply.read(4096).decode("utf-8", "replace")
    except Exception:
        return None
    match = re.search(r'name="ares-token" content="([^"]+)"', page)
    return match.group(1) if match else None


def _edge() -> str | None:
    found = shutil.which("msedge")
    if found:
        return found
    if sys.platform == "win32":
        try:
            import winreg
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as key:
                        path = winreg.QueryValueEx(key, "")[0]
                        if path and Path(path).exists():
                            return path
                except OSError:
                    continue
        except ImportError:
            pass
    return next((p for p in _EDGE_PATHS if Path(p).exists()), None)


def open_window(port: int, home: Path) -> None:
    address = _address(port)
    edge = _edge()
    if not edge:
        webbrowser.open(address + "?app=desktop")
        return
    # A separate profile keeps the ARES window apart from the user's own browsing.
    profile = home / "window"
    subprocess.Popen([edge, f"--app={address}?app=desktop", f"--user-data-dir={profile}", "--window-size=1120,780",
                      "--no-first-run", "--no-default-browser-check"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=0x08000000 if sys.platform == "win32" else 0)


def quit_running(port: int) -> bool:
    token = _token(port)
    if not token:
        return False
    request = urllib.request.Request(_address(port) + "api/quit", data=b"{}", method="POST",
                                     headers={"X-ARES-Token": token, "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request, timeout=5).read()
    except Exception:
        pass
    for _ in range(40):                       # wait until it has really gone, so files can be replaced
        if not _token(port, 0.3):
            return True
        time.sleep(0.25)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ares.desktop")
    parser.add_argument("--background", action="store_true", help="start without opening the window")
    parser.add_argument("--quit", action="store_true", help="stop a running ARES")
    parser.add_argument("--home", help="folder for settings and data")
    parser.add_argument("--port", type=int)
    args = parser.parse_args(argv)
    if args.home:
        os.environ["ARES_HOME"] = args.home

    from .config import Config, home
    data = home()
    port = args.port or int(Config()["ui"]["port"])

    if args.quit:
        return 0 if quit_running(port) or not _token(port) else 1
    if _token(port):                          # already running: just show it
        if not args.background:
            open_window(port, data)
        return 0

    # pythonw has no console: keep a log so problems can be reported.
    if sys.stdout is None or sys.stderr is None:
        log = open(data / "ares.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    print(f"--- ARES starting {time.strftime('%Y-%m-%d %H:%M:%S')} on port {port}")

    if not args.background:
        def show_when_ready() -> None:
            for _ in range(120):
                if _token(port, 0.5):
                    open_window(port, data)
                    return
                time.sleep(0.25)
        threading.Thread(target=show_when_ready, daemon=True, name="ares-window").start()

    from .cli import ui
    ui(port, True, False, quit_with_window=not args.background, show_on_wake=args.background)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
