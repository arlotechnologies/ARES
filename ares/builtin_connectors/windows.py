"""Windows control: switch between apps, snap and size windows, open any Settings page, and the
built-in panels (task view, notifications, quick settings, clipboard history, screen snip)."""
from __future__ import annotations

import os

from .. import winutil

CONNECTOR = {
    "name": "windows",
    "title": "Windows Control",
    "description": "Switch apps, snap windows, open Settings pages and the Windows panels by voice.",
    "note": "Settings pages open for you to change; ARES does not change security settings itself.",
}

SETTINGS = {
    "wifi": "network-wifi", "network": "network-status", "bluetooth": "bluetooth", "display": "display",
    "night light": "nightlight", "sound": "sound", "battery": "batterysaver", "power": "powersleep",
    "notifications": "notifications", "focus": "focus", "apps": "appsfeatures", "default apps": "defaultapps",
    "startup apps": "startupapps", "storage": "storagesense", "update": "windowsupdate", "privacy": "privacy",
    "microphone": "privacy-microphone", "camera": "privacy-webcam", "mouse": "mousetouchpad",
    "keyboard": "typing", "language": "regionlanguage", "time": "dateandtime", "personalization": "personalization",
    "background": "personalization-background", "colors": "colors", "themes": "themes", "accounts": "yourinfo",
    "printers": "printers", "about": "about", "accessibility": "easeofaccess", "vpn": "network-vpn",
    "hotspot": "network-mobilehotspot", "airplane mode": "network-airplanemode", "multitasking": "multitasking",
}
_PANELS = {
    "task view": ("win", "tab"), "notifications": ("win", "n"), "quick settings": ("win", "a"),
    "clipboard history": ("win", "v"), "screen snip": ("win", "shift", "s"), "project": ("win", "p"),
    "desktop": ("win", "d"),
}
_SNAP = {"left": ("win", "left"), "right": ("win", "right"), "maximize": ("win", "up"), "minimize": ("win", "down")}


def register(api) -> None:
    def switch(args, ctx):
        wanted = args["app"].strip().lower()
        matches = [(h, t) for h, t in winutil.windows_list() if wanted in t.lower() and not t.startswith("ARES")]
        if not matches:
            raise api.fail(f"I can't see an open window for {args['app']}. Say \"open {args['app']}\" to start it.")
        hwnd, title = matches[0]
        winutil.focus_window(hwnd)
        return api.ok(f"Switched to {title}.")

    def snap(args, ctx):
        window = ctx.desk.target_window()
        if window:
            winutil.focus_window(window[0])
        winutil.press(*_SNAP[args["position"]])
        return api.ok({"left": "Snapped left.", "right": "Snapped right.", "maximize": "Maximised.",
                       "minimize": "Minimised."}[args["position"]])

    def panel(args, ctx):
        winutil.press(*_PANELS[args["panel"]])
        return api.ok(f"Opened {args['panel']}.")

    def settings(args, ctx):
        page = args["page"].strip().lower()
        os.startfile(f"ms-settings:{SETTINGS.get(page, '')}")
        return api.ok(f"Opened {page} settings." if page in SETTINGS else "Opened Settings.")

    def windows(args, ctx):
        titles = [t for _, t in winutil.windows_list() if not t.startswith("ARES")]
        if not titles:
            return api.ok("No windows are open.", data=[])
        return api.ok(f"{len(titles)} windows are open: " + "; ".join(titles[:8]), data=titles)

    api.tool(name="window_switch", description="Bring an open app's window to the front by name",
             risk="read_only", permission="apps", run=switch, preview=lambda a: f"Switch to {a.get('app')}?",
             params={"app": {"type": "string", "maxLength": 60}}, required=("app",),
             examples=("switch to chrome", "go to my notepad window", "chrome pe jao"))
    api.tool(name="window_snap", description="Snap the front window left or right, maximise or minimise it",
             risk="read_only", permission="apps", run=snap, preview=lambda a: f"Move the window: {a.get('position')}?",
             params={"position": {"type": "string", "enum": list(_SNAP)}}, required=("position",),
             examples=("snap this window to the left", "maximise the window"))
    api.tool(name="windows_panel", description="Open task view, notifications, quick settings, clipboard history, screen snip, project or show the desktop",
             risk="read_only", permission="apps", run=panel, preview=lambda a: f"Open {a.get('panel')}?",
             params={"panel": {"type": "string", "enum": list(_PANELS)}}, required=("panel",),
             examples=("show my notifications", "open clipboard history", "snip the screen"))
    api.tool(name="settings_open", description="Open a Windows Settings page such as wifi, bluetooth, display, sound, battery or update",
             risk="read_only", permission="system_settings", run=settings, preview=lambda a: f"Open {a.get('page')} settings?",
             params={"page": {"type": "string", "maxLength": 40}}, required=("page",),
             examples=("open bluetooth settings", "open display settings", "windows update kholo"))
    api.tool(name="windows_list", description="Say which app windows are open",
             risk="read_only", permission="apps", run=windows, preview=lambda a: "List open windows?",
             examples=("what windows are open", "which apps are open"))
