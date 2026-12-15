"""Read and write the Windows clipboard. Uses PowerShell under the hood, no extra libraries."""
from __future__ import annotations

import subprocess

CONNECTOR = {
    "name": "clipboard",
    "title": "Clipboard",
    "description": "Copy text to or read text from the Windows clipboard.",
    "note": "Uses PowerShell Set-Clipboard and Get-Clipboard. Works on Windows only.",
}

_PS_FLAGS = {"capture_output": True, "text": True, "creationflags": 0x08000000}


def _ps(command: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell", "-NoProfile", "-Command", command], **_PS_FLAGS
    )


def register(api) -> None:
    def copy_run(args, ctx):
        text = args["text"]
        result = _ps(f"Set-Clipboard -Value {_escape(text)}")
        if result.returncode != 0:
            raise api.fail(f"Clipboard copy failed: {result.stderr.strip()}")
        return api.ok("Copied to clipboard.", undo=lambda _ctx: _ps("Set-Clipboard -Value ''"))

    def read_run(args, ctx):
        result = _ps("Get-Clipboard")
        if result.returncode != 0:
            raise api.fail(f"Clipboard read failed: {result.stderr.strip()}")
        content = result.stdout.rstrip("\r\n")
        if not content:
            return api.ok("The clipboard is empty.", data="")
        preview_text = content[:200] + ("…" if len(content) > 200 else "")
        return api.ok(f"Clipboard contains: {preview_text}", data=content)

    api.tool(
        name="clipboard_copy",
        description="Copy text to the Windows clipboard",
        risk="reversible", permission="apps", run=copy_run,
        preview=lambda a: f"Copy \"{a.get('text', '')[:80]}\" to the clipboard?",
        params={"text": {"type": "string", "maxLength": 50000}},
        required=("text",),
        examples=("copy hello world to clipboard",),
    )

    api.tool(
        name="clipboard_read",
        description="Read the current contents of the Windows clipboard",
        risk="read_only", permission="apps", run=read_run,
        preview=lambda a: "Read the clipboard?",
        params={},
        required=(),
        examples=("what's on my clipboard", "read clipboard"),
    )


def _escape(text: str) -> str:
    """Escape a string for safe embedding in a PowerShell single-quoted literal."""
    return "'" + text.replace("'", "''") + "'"
