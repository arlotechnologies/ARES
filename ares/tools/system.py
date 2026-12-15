"""System: clock, set_volume, mute, set_brightness, set_theme, set_font_size, screenshot."""
from __future__ import annotations

import ctypes
import os
from datetime import datetime
from pathlib import Path

from .. import winutil
from ..registry import Registry, Result, Risk, Tool, ToolError
from . import undo_handler

# Windows Core Audio through a small C# shim (there is no built-in PowerShell command for volume).
_AUDIO = r"""
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
  int f(); int g(); int h(); int i();
  int SetMasterVolumeLevelScalar(float fLevel, Guid pguidEventContext);
  int j();
  int GetMasterVolumeLevelScalar(out float pfLevel);
  int k(); int l(); int m(); int n();
  int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, Guid pguidEventContext);
  int GetMute(out bool pbMute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref Guid id, int clsCtx, int activationParams, out IAudioEndpointVolume aev); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f(); int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public class AresAudio {
  static IAudioEndpointVolume Vol() {
    var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
    IMMDevice dev = null;
    Marshal.ThrowExceptionForHR(enumerator.GetDefaultAudioEndpoint(0, 1, out dev));
    IAudioEndpointVolume epv = null;
    var epvid = typeof(IAudioEndpointVolume).GUID;
    Marshal.ThrowExceptionForHR(dev.Activate(ref epvid, 23, 0, out epv));
    return epv;
  }
  public static float Volume {
    get { float v = -1; Marshal.ThrowExceptionForHR(Vol().GetMasterVolumeLevelScalar(out v)); return v; }
    set { Marshal.ThrowExceptionForHR(Vol().SetMasterVolumeLevelScalar(value, Guid.Empty)); }
  }
  public static bool Mute {
    get { bool mute; Marshal.ThrowExceptionForHR(Vol().GetMute(out mute)); return mute; }
    set { Marshal.ThrowExceptionForHR(Vol().SetMute(value, Guid.Empty)); }
  }
}
'@
if ($env:ARES_VOL) { [AresAudio]::Volume = [int]$env:ARES_VOL / 100.0 }
if ($env:ARES_MUTE) { [AresAudio]::Mute = ($env:ARES_MUTE -eq '1') }
"$([math]::Round([AresAudio]::Volume * 100)) $([int][AresAudio]::Mute)"
"""


def audio(volume: int | None = None, mute: bool | None = None) -> tuple[int, bool]:
    """Read (and optionally set) the master volume 0-100 and mute state."""
    env = {"ARES_VOL": "" if volume is None else str(volume),
           "ARES_MUTE": "" if mute is None else ("1" if mute else "0")}
    level, muted = winutil.ps(_AUDIO, env, timeout=40).split()[-2:]
    return int(level), muted == "1"


def brightness(level: int | None = None) -> int:
    try:
        if level is not None:
            winutil.ps("$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1;"
                       "Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness "
                       "-Arguments @{Timeout=[uint32]1; Brightness=[byte]$env:ARES_LEVEL} | Out-Null",
                       {"ARES_LEVEL": level})
        out = winutil.ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | "
                         "Select-Object -First 1).CurrentBrightness")
        return int(out)
    except (winutil.WinError, ValueError):
        raise ToolError("This screen does not let me control its brightness.") from None


_THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def theme(mode: str | None = None) -> str:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
        try:
            current = "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
        except FileNotFoundError:
            current = "light"
        if mode is not None:
            value = 1 if mode == "light" else 0
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, value)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, value)
    if mode is not None:
        user32 = ctypes.windll.user32
        user32.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
                                               ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
        user32.SendMessageTimeoutW(0xFFFF, 0x001A, None, "ImmersiveColorSet", 0x0002, 200, None)
    return current


_SHOT = r"""
Add-Type -Namespace Ares -Name Dpi -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
[Ares.Dpi]::SetProcessDPIAware() | Out-Null
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
$bmp.Save($env:ARES_OUT, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
"""


def _clock(args, ctx) -> Result:
    now = datetime.now()
    return Result(True, f"It is {now.hour % 12 or 12}:{now.minute:02d} {'AM' if now.hour < 12 else 'PM'}.")


def _target(args, current: int) -> int:
    if args.get("level") is not None:
        return args["level"]
    if args.get("delta") is not None:
        return max(0, min(100, current + args["delta"]))
    raise ToolError("Tell me a level between 0 and 100.")


def _level_preview(what: str):
    def preview(args) -> str:
        if args.get("level") is not None:
            return f"Set {what} to {args['level']}?"
        delta = args.get("delta") or 0
        return f"Turn {what} {'up' if delta > 0 else 'down'} by {abs(delta)}?"
    return preview


def _set_volume(args, ctx) -> Result:
    before, _ = audio()
    after, _ = audio(volume=_target(args, before))
    return Result(True, f"The volume is now set to {after}.", undo={"kind": "volume", "level": before})


@undo_handler("volume")
def _undo_volume(payload, ctx) -> str:
    level, _ = audio(volume=payload["level"])
    return f"Volume back to {level}."


def _mute(args, ctx) -> Result:
    on = args.get("on", True)
    _, before = audio()
    audio(mute=on)
    return Result(True, "Muted." if on else "Unmuted.", undo={"kind": "mute", "on": before})


@undo_handler("mute")
def _undo_mute(payload, ctx) -> str:
    audio(mute=payload["on"])
    return "Muted again." if payload["on"] else "Unmuted."


def _set_brightness(args, ctx) -> Result:
    before = brightness()
    after = brightness(_target(args, before))
    return Result(True, f"The brightness is now set to {after}.", undo={"kind": "brightness", "level": before})


@undo_handler("brightness")
def _undo_brightness(payload, ctx) -> str:
    return f"Brightness back to {brightness(payload['level'])}."


def _set_theme(args, ctx) -> Result:
    before = theme(args["mode"])
    return Result(True, f"Windows is now in {args['mode']} mode.", undo={"kind": "theme", "mode": before})


@undo_handler("theme")
def _undo_theme(payload, ctx) -> str:
    theme(payload["mode"])
    return f"Back to {payload['mode']} mode."


def _set_font_size(args, ctx) -> Result:
    os.startfile("ms-settings:easeofaccess-display")
    return Result(True, "I can't change text size directly yet, so I opened the Text size setting for you.")


def _screenshot(args, ctx) -> Result:
    folder = winutil.known_folder("pictures") / "ARES Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"Screenshot {datetime.now():%Y-%m-%d %H%M%S}.png"
    winutil.ps(_SHOT, {"ARES_OUT": str(target)}, timeout=40)
    if not target.exists():
        raise ToolError("The screenshot could not be saved.")
    ctx.desk.last_file = str(target)
    return Result(True, "I have saved the screenshot in Pictures, in the ARES Screenshots folder.",
                  undo={"kind": "recycle", "paths": [str(target)]}, data={"path": str(target)})


def _quit_ares(args, ctx) -> Result:
    return Result(True, "Closing ARES now.", data={"shutdown": True})


def register(registry: Registry) -> None:
    level = {"level": {"type": "integer", "minimum": 0, "maximum": 100},
             "delta": {"type": "integer", "minimum": -100, "maximum": 100}}
    registry.register(Tool(
        name="clock", description="Tell the current time",
        risk=Risk.READ_ONLY, permission=None, run=_clock, preview=lambda a: "Tell the time?",
        examples=("What time is it", "time kya hai", "time entha")))
    registry.register(Tool(
        name="quit_ares", description="Quit and close the ARES application",
        risk=Risk.REVERSIBLE, permission=None, run=_quit_ares,
        preview=lambda a: 'Are you sure you want to quit ARES? Say "yes" to close it, or "no" to keep it open.',
        examples=("Quit ARES", "Close ARES", "Exit the assistant")))
    registry.register(Tool(
        name="set_volume", description="Set the speaker volume to a level 0-100, or change it by a delta",
        risk=Risk.REVERSIBLE, permission="system_settings", run=_set_volume,
        preview=_level_preview("the volume"), params=level,
        examples=("Volume to 30", "turn the volume up", "volume 30 karo")))
    registry.register(Tool(
        name="mute", description="Mute or unmute the speakers",
        risk=Risk.REVERSIBLE, permission="system_settings", run=_mute,
        preview=lambda a: "Mute the sound?" if a.get("on", True) else "Unmute the sound?",
        params={"on": {"type": "boolean"}}, examples=("Mute", "unmute")))
    registry.register(Tool(
        name="set_brightness", description="Set the screen brightness to a level 0-100, or change it by a delta",
        risk=Risk.REVERSIBLE, permission="system_settings", run=_set_brightness,
        preview=_level_preview("the brightness"), params=level,
        examples=("Brightness to 60", "make the screen brighter")))
    registry.register(Tool(
        name="set_theme", description="Switch Windows between dark mode and light mode",
        risk=Risk.REVERSIBLE, permission="system_settings", run=_set_theme,
        preview=lambda a: f"Switch to {a['mode']} mode?",
        params={"mode": {"type": "string", "enum": ["dark", "light"]}}, required=("mode",),
        examples=("Switch to dark mode", "light mode")))
    registry.register(Tool(
        name="set_font_size", description="Open the Windows setting that changes text size",
        risk=Risk.REVERSIBLE, permission="system_settings", run=_set_font_size,
        preview=lambda a: "Open the Text size setting?",
        examples=("Change the font size", "make the text bigger")))
    registry.register(Tool(
        name="screenshot", description="Take a picture of the whole screen and save it",
        risk=Risk.REVERSIBLE, permission="files", run=_screenshot,
        preview=lambda a: "Take a screenshot?",
        examples=("Take a screenshot",)))
