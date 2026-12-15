"""What "this file", "it" and "this window" refer to."""
from __future__ import annotations

import threading
import time

from . import winutil

_SELECTED = r"""
$shell = New-Object -ComObject Shell.Application
$front = [int64]$env:ARES_HWND
$all = @()
$hit = $null
foreach ($w in $shell.Windows()) {
  try { $sel = @($w.Document.SelectedItems() | ForEach-Object { $_.Path }) } catch { continue }
  if ($sel.Count -eq 0) { continue }
  if ([int64]$w.HWND -eq $front) { $hit = $sel }
  $all += ,$sel
}
if ($null -ne $hit) { $hit } elseif ($all.Count -eq 1) { $all[0] }
"""

_FRONT_FOLDER = r"""
$shell = New-Object -ComObject Shell.Application
$front = [int64]$env:ARES_HWND
foreach ($w in $shell.Windows()) {
  try { if ([int64]$w.HWND -eq $front) { $w.Document.Folder.Self.Path } } catch { continue }
}
"""


class Desk:
    """Tracks the window that was in front before ARES, and the last file ARES touched."""

    own_prefix = "ARES"

    def __init__(self):
        self.last_file: str | None = None
        self.last_folder: str | None = None
        self.last_site: tuple[str, float] | None = None   # (site, when), for follow-up searches
        self._last_window: tuple[int, str] | None = None
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> None:
        if self._thread or not winutil.IS_WIN:
            return
        self._running = True
        self._thread = threading.Thread(target=self._poll, daemon=True, name="ares-desk")
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _poll(self) -> None:
        while self._running:
            self._sample()
            time.sleep(0.5)

    def _sample(self) -> None:
        try:
            front = winutil.foreground_window()
        except Exception:
            return
        if front and front[1] and not front[1].startswith(self.own_prefix):
            self._last_window = front

    def target_window(self) -> tuple[int, str] | None:
        self._sample()
        if self._last_window and winutil.window_exists(self._last_window[0]):
            return self._last_window
        return None

    def selected_files(self) -> list[str]:
        if not winutil.IS_WIN:
            return []
        window = self.target_window()
        try:
            out = winutil.ps(_SELECTED, {"ARES_HWND": window[0] if window else 0}, timeout=15)
        except winutil.WinError:
            return []
        return [line.strip() for line in out.splitlines() if line.strip()]

    def front_folder(self) -> str | None:
        """Folder shown in the File Explorer window that is in front, if any."""
        window = self.target_window()
        if not window:
            return None
        try:
            out = winutil.ps(_FRONT_FOLDER, {"ARES_HWND": window[0]}, timeout=15)
        except winutil.WinError:
            return None
        line = out.splitlines()[0].strip() if out else ""
        return line if line and not line.startswith("::") else None
