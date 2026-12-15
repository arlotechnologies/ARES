"""Windows helpers: PowerShell, known folders, Recycle Bin, foreground window."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import uuid
from pathlib import Path

IS_WIN = sys.platform == "win32"
_NO_WINDOW = 0x08000000


class WinError(RuntimeError):
    pass


def ps(script: str, env: dict | None = None, timeout: float = 30) -> str:
    """Run a fixed PowerShell script. Values from the user go in env, never in the script text."""
    if not IS_WIN:
        raise WinError("This action only works on Windows")
    full_env = dict(os.environ)
    full_env.update({key: str(value) for key, value in (env or {}).items()})
    prefix = "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", prefix + script],
            capture_output=True, env=full_env, timeout=timeout, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise WinError("Windows took too long to answer") from None
    if done.returncode != 0:
        raise WinError(done.stderr.decode("utf-8", "replace").strip()[:400] or "PowerShell failed")
    return done.stdout.decode("utf-8", "replace").strip()


# ---------------------------------------------------------------- known folders
_FOLDER_IDS = {
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}
FOLDER_NAMES = tuple(_FOLDER_IDS)


def folder_key(name: str) -> str | None:
    key = name.strip().lower().removeprefix("my ").removesuffix(" folder").strip()
    if key in _FOLDER_IDS:
        return key
    if key + "s" in _FOLDER_IDS:
        return key + "s"
    return None


def known_folder(name: str) -> Path:
    """Real location of Documents, Downloads and so on (follows OneDrive redirection)."""
    key = folder_key(name)
    if key is None:
        raise WinError(f"Unknown folder: {name}")
    if not IS_WIN:
        return Path.home() / key.capitalize()
    raw = uuid.UUID(_FOLDER_IDS[key]).bytes_le
    guid = (ctypes.c_ubyte * 16)(*raw)
    out = ctypes.c_void_p()
    shell32 = ctypes.windll.shell32
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                             ctypes.POINTER(ctypes.c_void_p)]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) != 0 or not out.value:
        return Path.home() / key.capitalize()
    try:
        return Path(ctypes.wstring_at(out.value))
    finally:
        ctypes.windll.ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.ole32.CoTaskMemFree(out)


# ---------------------------------------------------------------- Recycle Bin
def recycle(paths: list[str]) -> None:
    """Move files or folders to the Recycle Bin. Never deletes permanently."""
    if not paths:
        return
    if not IS_WIN:
        raise WinError("The Recycle Bin only exists on Windows")
    from ctypes import wintypes

    class FileOp(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort),
                    ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]

    joined = "\0".join(str(Path(p)) for p in paths) + "\0"
    buffer = ctypes.create_unicode_buffer(joined, len(joined) + 1)
    op = FileOp()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = ctypes.cast(buffer, wintypes.LPCWSTR)
    op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # allow undo, no confirm, silent, no error box
    shell32 = ctypes.windll.shell32
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(FileOp)]
    code = shell32.SHFileOperationW(ctypes.byref(op))
    if code != 0 or op.fAnyOperationsAborted:
        raise WinError(f"Windows could not move the items to the Recycle Bin (code {code})")


_RESTORE = r"""
$targets = $env:ARES_PATHS -split "`n" | Where-Object { $_ }
$bin = (New-Object -ComObject Shell.Application).NameSpace(10)
$restored = 0
foreach ($target in $targets) {
  if (Test-Path -LiteralPath $target) { continue }
  $leaf = Split-Path -Leaf $target
  $dir = Split-Path -Parent $target
  $match = $null
  foreach ($item in @($bin.Items())) {
    $from = $item.ExtendedProperty('System.Recycle.DeletedFrom')
    if ($from -ne $dir) { continue }
    $name = $item.Name
    $ext = [IO.Path]::GetExtension($item.Path)
    if ($name -eq $leaf -or ($name + $ext) -eq $leaf) { $match = $item }
  }
  if ($null -eq $match) { continue }
  $match.InvokeVerb('undelete')
  $tries = 0
  while (-not (Test-Path -LiteralPath $target) -and $tries -lt 20) { Start-Sleep -Milliseconds 100; $tries++ }
  if (-not (Test-Path -LiteralPath $target)) { Move-Item -LiteralPath $match.Path -Destination $target }
  if (Test-Path -LiteralPath $target) { $restored++ }
}
$restored
"""


def restore_from_recycle(paths: list[str]) -> int:
    """Restore items to their original location. Returns how many came back."""
    out = ps(_RESTORE, {"ARES_PATHS": "\n".join(paths)}, timeout=120)
    try:
        return int(out.splitlines()[-1])
    except (ValueError, IndexError):
        return 0


# ---------------------------------------------------------------- windows
def foreground_window() -> tuple[int, str] | None:
    if not IS_WIN:
        return None
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    return int(hwnd), window_title(int(hwnd))


def window_title(hwnd: int) -> str:
    user32 = ctypes.windll.user32
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, 512)
    return buffer.value


def window_exists(hwnd: int) -> bool:
    user32 = ctypes.windll.user32
    user32.IsWindow.argtypes = [ctypes.c_void_p]
    return bool(user32.IsWindow(hwnd))


def close_window(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    user32.PostMessageW(hwnd, 0x0010, None, None)  # WM_CLOSE: the app may still ask to save


def set_console_title(title: str) -> None:
    if IS_WIN:
        ctypes.windll.kernel32.SetConsoleTitleW(title)


# ---------------------------------------------------------------- keys and windows (used by connectors)
VK = {"win": 0x5B, "shift": 0x10, "ctrl": 0x11, "alt": 0x12, "tab": 0x09, "left": 0x25, "up": 0x26,
      "right": 0x27, "down": 0x28, "a": 0x41, "d": 0x44, "n": 0x4E, "p": 0x50, "s": 0x53, "v": 0x56,
      "play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def press(*names: str) -> None:
    """Press a key combination, for example press("win", "left"). Keys are released in reverse order."""
    if not IS_WIN:
        raise WinError("This action only works on Windows")
    user32 = ctypes.windll.user32
    codes = [VK[name] for name in names]
    for code in codes:
        user32.keybd_event(code, 0, 0, 0)
    for code in reversed(codes):
        user32.keybd_event(code, 0, 2, 0)


def windows_list() -> list[tuple[int, str]]:
    """Visible top-level windows that have a title."""
    if not IS_WIN:
        return []
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found: list[tuple[int, str]] = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):   # 4 = GW_OWNER: skip tool windows
            title = window_title(hwnd)
            if title and title not in ("Program Manager", "Windows Input Experience", "ARES avatar", "tk"):
                found.append((int(hwnd), title))
        return True

    user32.EnumWindows(proto(visit), 0)
    return found


def focus_window(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    if user32.IsIconic(ctypes.c_void_p(hwnd)):
        user32.ShowWindow(hwnd, 9)                 # SW_RESTORE
    press("alt")                                   # Windows only lets the active app change focus; a key press counts
    user32.SetForegroundWindow(hwnd)
