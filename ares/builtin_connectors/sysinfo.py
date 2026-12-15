"""System information: CPU, RAM, disk, OS, uptime, and battery status via ctypes (Windows)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import os
import platform
import shutil
import time

CONNECTOR = {
    "name": "sysinfo",
    "title": "System Info",
    "description": "Report CPU, RAM, disk space, OS version, uptime, and battery status.",
    "note": "Windows only. Uses ctypes for battery and RAM — no external libraries.",
}

# ─── ctypes structures ──────────────────────────────────────────────────────────

class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.wintypes.DWORD),
        ("dwMemoryLoad", ctypes.wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.wintypes.DWORD),
        ("BatteryFullLifeTime", ctypes.wintypes.DWORD),
    ]


# ─── helpers ─────────────────────────────────────────────────────────────────────

def _get_cpu_name() -> str:
    """Read the CPU name from the Windows registry via ctypes/platform."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        winreg.CloseKey(key)
        return name.strip()
    except Exception:
        return platform.processor() or "Unknown"


def _get_ram_gb() -> float:
    mem = _MEMORYSTATUSEX()
    mem.dwLength = ctypes.sizeof(mem)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
    return round(mem.ullTotalPhys / (1024 ** 3), 1)


def _get_disk_free(path: str = "C:\\") -> str:
    usage = shutil.disk_usage(path)
    free_gb = round(usage.free / (1024 ** 3), 1)
    total_gb = round(usage.total / (1024 ** 3), 1)
    return f"{free_gb} GB free of {total_gb} GB"


def _get_uptime() -> str:
    ms = ctypes.windll.kernel32.GetTickCount64()
    secs = ms // 1000
    hours, remainder = divmod(secs, 3600)
    minutes, _ = divmod(remainder, 60)
    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days}d {hours}h {minutes}m"
    return f"{hours}h {minutes}m"


def _get_battery() -> dict | None:
    status = _SYSTEM_POWER_STATUS()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    percent = status.BatteryLifePercent
    if percent > 100:          # 255 means unknown / no battery
        return None
    charging = status.ACLineStatus == 1
    remaining_secs = status.BatteryLifeTime
    if remaining_secs == 0xFFFFFFFF:
        remaining = "unknown"
    else:
        h, m = divmod(remaining_secs // 60, 60)
        remaining = f"{h}h {m}m"
    return {"percent": percent, "charging": charging, "remaining": remaining}


# ─── register ───────────────────────────────────────────────────────────────────

def register(api) -> None:
    def sysinfo_run(args, ctx):
        cpu = _get_cpu_name()
        ram = _get_ram_gb()
        disk = _get_disk_free()
        os_ver = f"{platform.system()} {platform.version()}"
        uptime = _get_uptime()
        summary = (
            f"CPU: {cpu}. "
            f"RAM: {ram} GB. "
            f"Disk: {disk}. "
            f"OS: {os_ver}. "
            f"Uptime: {uptime}."
        )
        return api.ok(summary, data={
            "cpu": cpu, "ram_gb": ram, "disk": disk,
            "os": os_ver, "uptime": uptime,
        })

    def battery_run(args, ctx):
        info = _get_battery()
        if info is None:
            return api.ok("No battery detected or battery status unavailable.")
        state = "charging" if info["charging"] else "discharging"
        msg = f"Battery is at {info['percent']}%, {state}."
        if info["remaining"] != "unknown" and not info["charging"]:
            msg += f" About {info['remaining']} remaining."
        return api.ok(msg, data=info)

    api.tool(
        name="system_info",
        description="Show CPU, RAM, disk space, OS version, and uptime",
        risk="read_only", permission=None, run=sysinfo_run,
        preview=lambda a: "Show system information?",
        params={},
        required=(),
        examples=("what are my system specs", "how much RAM do I have", "system info"),
    )

    api.tool(
        name="battery_status",
        description="Show battery percentage, charging state, and time remaining",
        risk="read_only", permission=None, run=battery_run,
        preview=lambda a: "Check battery status?",
        params={},
        required=(),
        examples=("what's my battery at", "am I charging", "battery status"),
    )
