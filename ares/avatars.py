"""Each connector's own avatar: body shape, colour and accessory. One place for both the Connectors screen
(the plush 3D avatars) and the on-screen avatar that flies out to do that connector's actions."""
from __future__ import annotations

import colorsys

AVATARS = {
    "whatsapp": {"type": "puddle", "color": "#25D366"},
    "gmail": {"type": "cloud", "color": "#EA4335", "bowTie": True},
    "google_meet": {"type": "circle", "color": "#00A884", "headphones": True},
    "spotify": {"type": "blob", "color": "#1DB954", "headphones": True},
    "youtube": {"type": "clover", "color": "#FF2D2D", "hat": "party"},
    "github": {"type": "cat", "color": "#3D4450", "glasses": "round"},
    "discord": {"type": "droid", "color": "#5865F2", "headphones": True},
    "twitter": {"type": "triangle", "color": "#1F1F23", "glasses": "shades"},
    "linkedin": {"type": "square", "color": "#0A66C2", "bowTie": True},
    "maps": {"type": "drop", "color": "#34A853", "hat": "beanie"},
    "notion": {"type": "pebble", "color": "#EDEAE4", "glasses": "square"},
    "sheets": {"type": "flower", "color": "#0F9D58"},
    "calculator": {"type": "hexagon", "color": "#FF8A5B", "glasses": "round"},
    "converter": {"type": "pill", "color": "#6C63FF"},
    "clipboard": {"type": "ghost", "color": "#F4F1EC"},
    "processes": {"type": "mech", "color": "#64748B"},
    "sysinfo": {"type": "alien", "color": "#A3E635"},
    "weather": {"type": "cloud", "color": "#7DD3FC"},
    "news": {"type": "square", "color": "#F97316", "glasses": "square"},
    "music": {"type": "blob", "color": "#EC4899", "headphones": True},
    "timer": {"type": "circle", "color": "#F59E0B"},
    "translate": {"type": "alien", "color": "#22D3EE", "glasses": "round"},
    "dictionary": {"type": "pebble", "color": "#C084FC", "glasses": "round"},
    "wifi": {"type": "drop", "color": "#38BDF8"},
    "power": {"type": "hexagon", "color": "#EF4444"},
    "windows": {"type": "square", "color": "#0078D4", "hat": "crown"},
    "telegram": {"type": "drop", "color": "#29A9EB"},
}
SPARE = ["clover", "flower", "triangle", "blob", "circle", "drop", "star", "droid", "alien", "hexagon", "cat",
         "cloud", "pill", "pebble", "puddle"]
ARES = {"type": "orb", "color": "#3D3FD8"}       # ARES's own actions: the glowing orb


def spec(name: str | None) -> dict:
    if not name:
        return dict(ARES)
    if name in AVATARS:
        return dict(AVATARS[name])
    value = 0
    for ch in name:                              # the same hash the interface used, so looks never change
        value = (value * 31 + ord(ch)) & 0xFFFFFFFF
    r, g, b = colorsys.hls_to_rgb((value % 360) / 360, 0.58, 0.70)
    return {"type": SPARE[value % len(SPARE)], "color": "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))}


def shade(color: str, factor: float) -> str:
    """Lighter (factor > 1) or darker (< 1) version of a hex colour, for the 2D avatar's light and shadow."""
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb(h, max(0.0, min(1.0, l * factor)), s)
    return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))
