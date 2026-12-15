"""Check the real Windows calls without changing anything the user would notice.

Reads the volume, brightness and theme and writes the same values back, resolves known
folders, looks up an app in the Start menu, and sends one scratch file to the real
Recycle Bin and restores it.

    python scripts/smoke_windows.py
"""
from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ares import winutil            # noqa: E402
from ares.context import Desk       # noqa: E402
from ares.tools import apps, system  # noqa: E402


def check(name, fn) -> bool:
    try:
        print(f"PASS  {name}: {fn()}")
        return True
    except Exception as error:
        print(f"FAIL  {name}: {error}")
        traceback.print_exc(limit=1)
        return False


def recycle_round_trip() -> str:
    folder = Path(tempfile.mkdtemp(prefix="ares-smoke-", dir=str(Path.home())))
    target = folder / "ares smoke test.txt"
    target.write_text("safe to delete", encoding="utf-8")
    winutil.recycle([str(target)])
    if target.exists():
        raise RuntimeError("file was not removed")
    restored = winutil.restore_from_recycle([str(target)])
    ok = target.exists() and target.read_text(encoding="utf-8") == "safe to delete"
    target.unlink(missing_ok=True)
    folder.rmdir()
    if not ok:
        raise RuntimeError(f"file did not come back (restored={restored})")
    return "deleted to the Recycle Bin and restored"


def volume_round_trip() -> str:
    level, muted = system.audio()
    again, muted_again = system.audio(volume=level, mute=muted)
    if (again, muted_again) != (level, muted):
        raise RuntimeError(f"wrote {level}/{muted}, read back {again}/{muted_again}")
    return f"volume {level}, muted {muted} (written back unchanged)"


def theme_round_trip() -> str:
    current = system.theme()
    system.theme(current)
    return f"{current} (written back unchanged)"


def brightness_round_trip() -> str:
    level = system.brightness()
    return f"{system.brightness(level)} (written back unchanged)"


def main() -> int:
    desk = Desk()
    results = [
        check("known folders", lambda: {k: str(winutil.known_folder(k)) for k in ("documents", "downloads")}),
        check("foreground window", lambda: (winutil.foreground_window() or (0, "none"))[1][:40]),
        check("explorer selection", lambda: f"{len(desk.selected_files())} file(s) selected"),
        check("start menu lookup", lambda: apps._start_menu("Notepad")),
        check("volume", volume_round_trip),
        check("theme", theme_round_trip),
        check("brightness", brightness_round_trip),
        check("recycle bin", recycle_round_trip),
    ]
    print(f"\n{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
