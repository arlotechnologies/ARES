"""Media controls for whatever is playing: Spotify, YouTube, VLC, Windows Media Player, a browser tab."""
from __future__ import annotations

from ..winutil import press

CONNECTOR = {
    "name": "music",
    "title": "Media Controls",
    "description": "Play, pause, skip and go back in whatever is playing on this laptop.",
    "note": "Uses the Windows media keys, so it works with any player that shows up in the volume pop-up.",
}

_ACTIONS = {"play_pause": "Play or pause", "next": "Next track", "previous": "Previous track", "stop": "Stop"}


def register(api) -> None:
    def run(args, ctx):
        action = args["action"]
        press(action)
        return api.ok(f"{_ACTIONS[action]}.")

    api.tool(
        name="media_control", description="Play, pause, skip to the next or previous track, or stop the media that is playing",
        risk="read_only", permission="apps", run=run,
        preview=lambda a: f"{_ACTIONS.get(a.get('action', ''), 'Control media')}?",
        params={"action": {"type": "string", "enum": list(_ACTIONS)}}, required=("action",),
        examples=("pause the music", "next song", "previous track", "gaana roko", "paata aapu"))
