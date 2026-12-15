"""Calendar and reminders. The calendar is local (SQLite) and exported to an .ics file."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta

from ..config import home
from ..registry import Registry, Result, Risk, Tool, ToolError
from ..textutil import friendly_time
from . import undo_handler

_timers: dict[int, threading.Timer] = {}


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def export_ics(store) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ARES//EN"]
    for event in store.all_events():
        start = datetime.fromisoformat(event["start"])
        end = start + timedelta(hours=1)
        lines += ["BEGIN:VEVENT", f"UID:ares-{event['id']}@localhost",
                  f"DTSTAMP:{datetime.now():%Y%m%dT%H%M%S}",
                  f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}",
                  f"SUMMARY:{_escape(event['title'])}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    path = home() / "calendar.ics"
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return str(path)


def _parse_start(raw: str) -> datetime:
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        raise ToolError("I couldn't understand that date and time.") from None


def _calendar_read(args, ctx) -> Result:
    day = (args.get("day") or "today").lower()
    date = datetime.now().date() + timedelta(days=1 if day == "tomorrow" else 0)
    events = ctx.store.events_on(date.isoformat())
    if not events:
        return Result(True, f"Nothing on your calendar {day}.", data=[])
    parts = []
    for event in events:
        start = datetime.fromisoformat(event["start"])
        parts.append(f"{event['title']} at {start.hour % 12 or 12}:{start.minute:02d} "
                     f"{'AM' if start.hour < 12 else 'PM'}")
    count = len(events)
    return Result(True, f"You have {count} event{'s' if count != 1 else ''} {day}: " + "; ".join(parts) + ".",
                  data=events)


def _calendar_create(args, ctx) -> Result:
    start = _parse_start(args["start"])
    event_id = ctx.store.add_event(args["title"], start.strftime("%Y-%m-%dT%H:%M"))
    export_ics(ctx.store)
    return Result(True, f"Added {args['title']} on {friendly_time(start)}.",
                  undo={"kind": "event", "id": event_id})


def _create_preview(args) -> str:
    try:
        when = friendly_time(datetime.fromisoformat(args["start"]))
    except (ValueError, KeyError):
        when = args.get("start", "?")
    return f"Add \"{args.get('title', 'Event')}\" to your calendar on {when}?"


@undo_handler("event")
def _undo_event(payload, ctx) -> str:
    ctx.store.delete_event(payload["id"])
    export_ics(ctx.store)
    return "Removed the event."


# ---------------------------------------------------------------- reminders
def _fire(ctx, reminder_id: int, text: str) -> None:
    _timers.pop(reminder_id, None)
    ctx.store.finish_reminder(reminder_id)
    if ctx.engine:
        ctx.engine.announce(f"Reminder: {text}")
    notify_windows("ARES reminder", text)


_TOAST = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text></text><text></text></binding></visual></toast>")
$texts = $xml.GetElementsByTagName('text')
$texts.Item(0).AppendChild($xml.CreateTextNode($env:ARES_TITLE)) | Out-Null
$texts.Item(1).AppendChild($xml.CreateTextNode($env:ARES_BODY)) | Out-Null
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
"""


def notify_windows(title: str, body: str) -> None:
    """A Windows notification. Never fails the reminder if notifications are off."""
    from .. import winutil
    if not winutil.IS_WIN:
        return
    try:
        winutil.ps(_TOAST, {"ARES_TITLE": title[:60], "ARES_BODY": body[:200]}, timeout=15)
    except Exception:
        pass


def _schedule(ctx, reminder_id: int, due: float, text: str) -> None:
    timer = threading.Timer(max(0.0, due - time.time()), _fire, args=(ctx, reminder_id, text))
    timer.daemon = True
    _timers[reminder_id] = timer
    timer.start()


def restore(ctx) -> int:
    """Re-arm reminders saved before a restart."""
    pending = ctx.store.pending_reminders()
    for row in pending:
        if row["id"] not in _timers:
            _schedule(ctx, row["id"], row["due"], row["text"])
    return len(pending)


def _span(seconds: int) -> str:
    if seconds % 3600 == 0:
        n, unit = seconds // 3600, "hour"
    elif seconds % 60 == 0:
        n, unit = seconds // 60, "minute"
    else:
        n, unit = seconds, "second"
    return f"{n} {unit}{'s' if n != 1 else ''}"


def _reminder(args, ctx) -> Result:
    text = args.get("text") or "Reminder"
    due = time.time() + args["seconds"]
    reminder_id = ctx.store.add_reminder(due, text)
    _schedule(ctx, reminder_id, due, text)
    return Result(True, f"I'll remind you in {_span(args['seconds'])}.",
                  undo={"kind": "reminder", "id": reminder_id})


@undo_handler("reminder")
def _undo_reminder(payload, ctx) -> str:
    timer = _timers.pop(payload["id"], None)
    if timer:
        timer.cancel()
    ctx.store.finish_reminder(payload["id"])
    return "Reminder cancelled."


def register(registry: Registry) -> None:
    registry.register(Tool(
        name="calendar_read", description="List calendar events for today or tomorrow",
        risk=Risk.READ_ONLY, permission="calendar", run=_calendar_read,
        preview=lambda a: f"Read your calendar for {a.get('day', 'today')}?",
        params={"day": {"type": "string", "enum": ["today", "tomorrow"]}},
        examples=("What's on my calendar today", "any meetings tomorrow")))
    registry.register(Tool(
        name="calendar_create",
        description="Add an event to the calendar. start is local time as YYYY-MM-DDTHH:MM",
        risk=Risk.REVERSIBLE, permission="calendar", run=_calendar_create, preview=_create_preview,
        params={"title": {"type": "string", "maxLength": 200}, "start": {"type": "string", "maxLength": 20}},
        required=("title", "start"),
        examples=("Add a meeting tomorrow at 5", "schedule dentist on friday at 10 am")))
    registry.register(Tool(
        name="reminder", description="Remind the user after a number of seconds",
        risk=Risk.REVERSIBLE, permission="calendar", run=_reminder,
        preview=lambda a: f"Remind you in {_span(a['seconds'])}"
                          + (f" to {a['text']}?" if a.get("text") and a["text"] != "Reminder" else "?"),
        params={"seconds": {"type": "integer", "minimum": 1, "maximum": 604800},
                "text": {"type": "string", "maxLength": 200}},
        required=("seconds",),
        examples=("Remind me in 10 minutes", "remind me to call mom in 2 hours")))
