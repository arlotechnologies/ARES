"""Process manager: list top processes by memory and kill processes by name (Windows)."""
from __future__ import annotations

import csv
import io
import subprocess

CONNECTOR = {
    "name": "processes",
    "title": "Process Manager",
    "description": "List top processes by memory usage and kill processes by name.",
    "note": "Windows only. Uses tasklist and taskkill. Killing a process is destructive.",
}

_EXEC = {"capture_output": True, "text": True, "creationflags": 0x08000000}


def _parse_mem(mem_str: str) -> int:
    """Parse '123,456 K' into bytes."""
    return int(mem_str.replace(",", "").replace(" K", "").replace(" ", "").strip()) * 1024


# Stopping these breaks the Windows session or ARES itself.
_PROTECTED = {"system", "smss", "csrss", "wininit", "winlogon", "services", "lsass", "svchost", "dwm",
              "explorer", "fontdrvhost", "registry", "memory compression", "python", "pythonw", "ollama"}


def register(api) -> None:
    def list_run(args, ctx):
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"], **_EXEC
        )
        if result.returncode != 0:
            raise api.fail(f"tasklist failed: {result.stderr.strip()}")

        rows = []
        reader = csv.reader(io.StringIO(result.stdout))
        for row in reader:
            if len(row) < 5:
                continue
            name, pid, _session, _session_num, mem = row[0], row[1], row[2], row[3], row[4]
            try:
                mem_bytes = _parse_mem(mem)
            except (ValueError, IndexError):
                continue
            rows.append({"name": name, "pid": pid, "memory_mb": round(mem_bytes / (1024 * 1024), 1)})

        # Sort by memory descending, take top 15
        rows.sort(key=lambda r: r["memory_mb"], reverse=True)
        top = rows[:15]

        lines = [f"{r['name']} (PID {r['pid']}) — {r['memory_mb']} MB" for r in top]
        spoken = "Top processes by memory:\n" + "\n".join(lines)
        return api.ok(spoken[:900], data=top)

    def kill_run(args, ctx):
        name = args["name"].strip()
        if not name:
            raise api.fail("I need a process name to kill.")
        # Safety: only allow .exe-style names, no paths or wildcards
        if "\\" in name or "/" in name or "*" in name:
            raise api.fail("Please give a process name like notepad.exe, not a path or wildcard.")
        if name.lower().removesuffix(".exe") in _PROTECTED:
            raise api.fail(f"{name} is part of Windows or of ARES itself, so I won't stop it.")
        result = subprocess.run(
            ["taskkill", "/IM", name, "/F"], **_EXEC
        )
        output = (result.stdout + result.stderr).strip()
        if result.returncode != 0:
            raise api.fail(f"Could not kill {name}: {output}")
        return api.ok(f"Killed {name}.", data=output)

    api.tool(
        name="list_processes",
        description="List the top 15 processes by memory usage",
        risk="read_only", permission=None, run=list_run,
        preview=lambda a: "List top processes by memory?",
        params={},
        required=(),
        examples=("what's using the most memory", "show running processes"),
    )

    api.tool(
        name="kill_process",
        description="Kill a process by name (e.g. notepad.exe)",
        risk="destructive", permission="apps", run=kill_run,
        preview=lambda a: f"Force-kill all instances of {a.get('name', '?')}?",
        params={"name": {"type": "string", "maxLength": 260}},
        required=("name",),
        examples=("kill notepad.exe", "end the chrome process"),
    )
