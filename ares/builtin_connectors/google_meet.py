"""Google Calendar & Meet connector: instant meeting links and calendar event view."""
from __future__ import annotations

import urllib.parse
import webbrowser

CONNECTOR = {
    "name": "google_meet",
    "title": "Google Meet & Calendar",
    "description": "Start instant Google Meet calls, join meetings, and open Google Calendar.",
    "note": "Launches Google Meet or Calendar in your browser.",
}


def register(api) -> None:
    def start_meet(args, ctx):
        webbrowser.open("https://meet.google.com/new")
        return api.ok("Opened a new instant Google Meet call in your browser.")

    def join_meet(args, ctx):
        code = args["code"].strip().replace(" ", "").replace("https://meet.google.com/", "")
        webbrowser.open(f"https://meet.google.com/{code}")
        return api.ok(f"Joining Google Meet with code '{code}'.")

    def open_calendar(args, ctx):
        webbrowser.open("https://calendar.google.com")
        return api.ok("Opened Google Calendar.")

    api.tool(
        name="meet_start",
        description="Start a new instant video meeting on Google Meet",
        risk="read_only",
        permission="browser",
        run=start_meet,
        preview=lambda a: "Start a new Google Meet call?",
        params={},
        required=(),
        examples=("start a google meet", "new meeting on meet", "create meet link"),
    )

    api.tool(
        name="meet_join",
        description="Join an existing Google Meet meeting using meeting code or link",
        risk="read_only",
        permission="browser",
        run=join_meet,
        preview=lambda a: f"Join Google Meet '{a.get('code')}'?",
        params={"code": {"type": "string", "maxLength": 100}},
        required=("code",),
        examples=("join meet abc-defg-hij", "join meeting xyz-uvwx-rst"),
    )

    api.tool(
        name="gcal_open",
        description="Open Google Calendar in the browser",
        risk="read_only",
        permission="browser",
        run=open_calendar,
        preview=lambda a: "Open Google Calendar?",
        params={},
        required=(),
        examples=("open google calendar", "check gcal", "view google calendar"),
    )

