"""Spotify connector: play tracks/artists, control playback, pause, next via URI/web/media keys."""
from __future__ import annotations

import subprocess
import sys
import urllib.parse
import webbrowser

CONNECTOR = {
    "name": "spotify",
    "title": "Spotify",
    "description": "Play songs/artists, pause, resume, and skip tracks on Spotify.",
    "note": "Uses Spotify desktop URI scheme or Windows media controls. Works with free or premium accounts.",
}

# Windows virtual key codes for media
# VK_MEDIA_PLAY_PAUSE = 0xB3, VK_MEDIA_NEXT_TRACK = 0xB0, VK_MEDIA_PREV_TRACK = 0xB1
_PS_MEDIA_KEY = """
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class AudioKey {
    [DllImport("user32.dll")]
    public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
    public static void Send(byte key) {
        keybd_event(key, 0, 0, UIntPtr.Zero);
        keybd_event(key, 0, 2, UIntPtr.Zero);
    }
}
"@
[AudioKey]::Send({code})
"""

def _send_media_key(code: int) -> None:
    if sys.platform != "win32":
        return
    script = _PS_MEDIA_KEY.format(code=code)
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        creationflags=0x08000000,
    )


def register(api) -> None:
    def play(args, ctx):
        query = args.get("query", "").strip()
        if not query:
            # Just toggle play / resume
            _send_media_key(0xB3)
            return api.ok("Resumed Spotify playback.")
        
        # Open spotify search/play via URI scheme: spotify:search:<query>
        encoded = urllib.parse.quote(query)
        # Try launching native spotify URI first
        try:
            webbrowser.open(f"spotify:search:{encoded}")
            return api.ok(f"Searching and playing '{query}' on Spotify.")
        except Exception:
            webbrowser.open(f"https://open.spotify.com/search/{encoded}")
            return api.ok(f"Opening '{query}' on Spotify Web.")

    def pause(args, ctx):
        _send_media_key(0xB3)
        return api.ok("Toggled Spotify play/pause.")

    def next_track(args, ctx):
        _send_media_key(0xB0)
        return api.ok("Skipped to next track.")

    def prev_track(args, ctx):
        _send_media_key(0xB1)
        return api.ok("Skipped to previous track.")

    api.tool(
        name="spotify_play",
        description="Play a song, artist, album, or playlist on Spotify, or resume playback",
        risk="reversible",
        permission="apps",
        run=play,
        preview=lambda a: f"Play '{a.get('query')}' on Spotify?" if a.get("query") else "Resume Spotify?",
        params={"query": {"type": "string", "maxLength": 120}},
        required=(),
        examples=("play Bohemian Rhapsody on Spotify", "play Arijit Singh on spotify", "resume music"),
    )

    api.tool(
        name="spotify_pause",
        description="Pause or toggle current Spotify / media playback",
        risk="reversible",
        permission="apps",
        run=pause,
        preview=lambda a: "Pause music playback?",
        params={},
        required=(),
        examples=("pause spotify", "pause music", "stop the music"),
    )

    api.tool(
        name="spotify_next",
        description="Skip to the next song on Spotify",
        risk="reversible",
        permission="apps",
        run=next_track,
        preview=lambda a: "Skip to next track?",
        params={},
        required=(),
        examples=("next song", "skip track on spotify", "next track"),
    )

