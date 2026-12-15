"""WhatsApp, the free way: ARES opens WhatsApp with the message typed, and you press Send.

WhatsApp has no free interface that lets a program send from a personal account, so this
connector does not send by itself and needs no account sign-in.
"""
from __future__ import annotations

import re
import webbrowser
from urllib.parse import quote

CONNECTOR = {
    "name": "whatsapp",
    "title": "WhatsApp",
    "description": "Opens WhatsApp with a message ready for a phone number.",
    "note": "ARES types the message; you press Send. Use the full number with country code, such as 919876543210.",
}


def _digits(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def register(api) -> None:
    def run(args, ctx):
        phone = _digits(args["phone"])
        if not 8 <= len(phone) <= 15:
            raise api.fail("I need the full phone number with its country code.")
        webbrowser.open(f"https://wa.me/{phone}?text={quote(args['text'])}")
        return api.ok("WhatsApp is open with your message. Press Send to send it.")

    api.tool(
        name="whatsapp_message",
        description="Open WhatsApp with a message typed for a phone number (the user presses Send)",
        risk="reversible", permission="browser", run=run,
        preview=lambda a: f"Open WhatsApp with the message \"{a.get('text', '')[:80]}\" for {_digits(a.get('phone', ''))}?",
        params={"phone": {"type": "string", "maxLength": 20}, "text": {"type": "string", "maxLength": 1000}},
        required=("phone", "text"),
        examples=("send a WhatsApp to 919876543210 saying I am on my way",))
