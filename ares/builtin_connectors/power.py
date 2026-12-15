"""Power: lock, sleep, and restart or shut down with a one-minute countdown you can cancel."""
from __future__ import annotations

import ctypes
import subprocess

from .. import winutil

CONNECTOR = {
    "name": "power",
    "title": "Power",
    "description": "Lock the screen, put the laptop to sleep, restart or shut down.",
    "note": "Restart and shut down wait one minute so you can save your work; say \"cancel shutdown\" to stop it.",
}
_HIDDEN = 0x08000000


def _shutdown(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["shutdown", *args], capture_output=True, text=True, creationflags=_HIDDEN)


def register(api) -> None:
    def lock(args, ctx):
        ctypes.windll.user32.LockWorkStation()
        return api.ok("Locked.")

    def sleep(args, ctx):
        # SetSuspendState(hibernate=False, force=False, wakeupEventsDisabled=False)
        ctypes.windll.powrprof.SetSuspendState(False, False, False)
        return api.ok("Going to sleep.")

    def off(args, ctx):
        flag = "/r" if args["action"] == "restart" else "/s"
        done = _shutdown(flag, "/t", "60", "/c", "ARES: save your work. Say \"cancel shutdown\" to stop this.")
        if done.returncode != 0:
            raise api.fail(f"Windows refused: {(done.stderr or done.stdout).strip()[:160]}")
        word = "restart" if args["action"] == "restart" else "shut down"
        return api.ok(f"The laptop will {word} in one minute. Say \"cancel shutdown\" to stop it.")

    def cancel(args, ctx):
        done = _shutdown("/a")
        return api.ok("Cancelled." if done.returncode == 0 else "Nothing was scheduled.")

    if not winutil.IS_WIN:
        return
    api.tool(name="power_lock", description="Lock the screen", risk="reversible", permission="system_settings",
             run=lock, preview=lambda a: "Lock the screen?", examples=("lock my laptop", "lock the screen"))
    api.tool(name="power_sleep", description="Put the laptop to sleep", risk="reversible", permission="system_settings",
             run=sleep, preview=lambda a: "Put the laptop to sleep?", examples=("go to sleep", "sleep mode"))
    api.tool(name="power_off", description="Restart or shut down the laptop after a one-minute warning",
             risk="destructive", permission="system_settings", run=off,
             preview=lambda a: f"{'Restart' if a.get('action') == 'restart' else 'Shut down'} the laptop in one minute? Unsaved work in other apps may be lost.",
             params={"action": {"type": "string", "enum": ["restart", "shutdown"]}}, required=("action",),
             examples=("restart the laptop", "shut down the computer"))
    api.tool(name="power_cancel", description="Cancel a scheduled restart or shut down", risk="read_only",
             permission="system_settings", run=cancel, preview=lambda a: "Cancel the shutdown?",
             examples=("cancel shutdown", "don't restart"))
