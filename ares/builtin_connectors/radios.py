"""Wi-Fi and Bluetooth on and off, through Windows' own radio controls (no administrator rights)."""
from __future__ import annotations

from .. import winutil

CONNECTOR = {
    "name": "wifi",
    "title": "Wi-Fi & Bluetooth",
    "description": "Turn Wi-Fi and Bluetooth on or off, and say whether they are on.",
    "note": "Uses the same switches as Quick Settings. Turning Wi-Fi off disconnects the internet.",
}

_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
[Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType = WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus, Windows.System.Devices, ContentType = WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$all = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$radio = $all | Where-Object { "$($_.Kind)" -eq $env:ARES_KIND } | Select-Object -First 1
if (-not $radio) { 'missing'; exit }
if ($env:ARES_STATE) {
  [Windows.Devices.Radios.RadioState, Windows.System.Devices, ContentType = WindowsRuntime] | Out-Null
  $result = Await ($radio.SetStateAsync([Windows.Devices.Radios.RadioState]::$env:ARES_STATE)) ([Windows.Devices.Radios.RadioAccessStatus])
  "$result"
} else { "$($radio.State)" }
"""
_KIND = {"wifi": "WiFi", "bluetooth": "Bluetooth"}
_LABEL = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth"}


def radio(kind: str, state: str = "") -> str:
    return winutil.ps(_SCRIPT, {"ARES_KIND": _KIND[kind], "ARES_STATE": state}, timeout=30).strip().splitlines()[-1]


def register(api) -> None:
    def switch(args, ctx):
        kind, on = args["radio"], args["on"]
        before = radio(kind)
        if before == "missing":
            raise api.fail(f"This laptop has no {_LABEL[kind]} radio that Windows lets apps control.")
        result = radio(kind, "On" if on else "Off")
        if result != "Allowed":
            raise api.fail(f"Windows did not allow changing {_LABEL[kind]} ({result}).")
        return api.ok(f"{_LABEL[kind]} is {'on' if on else 'off'}.")

    def state(args, ctx):
        parts = []
        for kind in ("wifi", "bluetooth"):
            value = radio(kind)
            parts.append(f"{_LABEL[kind]} is {'not available' if value == 'missing' else value.lower()}")
        return api.ok(", ".join(parts) + ".")

    if not winutil.IS_WIN:
        return
    api.tool(name="radio_switch", description="Turn Wi-Fi or Bluetooth on or off",
             risk="reversible", permission="system_settings", run=switch,
             preview=lambda a: f"Turn {_LABEL.get(a.get('radio'), 'the radio')} {'on' if a.get('on') else 'off'}?",
             params={"radio": {"type": "string", "enum": ["wifi", "bluetooth"]}, "on": {"type": "boolean"}},
             required=("radio", "on"), examples=("turn off bluetooth", "turn wifi on", "bluetooth band karo"))
    api.tool(name="radio_status", description="Say whether Wi-Fi and Bluetooth are on",
             risk="read_only", permission="system_settings", run=state, preview=lambda a: "Check Wi-Fi and Bluetooth?",
             examples=("is bluetooth on", "is my wifi on"))
