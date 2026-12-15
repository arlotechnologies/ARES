"""Telegram through your own bot (free): ARES sends messages to your chat with it.

Create a bot with @BotFather, paste its token, send any message to the bot, then press Connect:
ARES finds your chat from that message.
"""
from __future__ import annotations

import re

from ._web import call

CONNECTOR = {
    "name": "telegram",
    "title": "Telegram",
    "description": "Send messages to yourself or a group through your own Telegram bot.",
    "note": "Make a bot with @BotFather, paste its token, send the bot any message, then press Connect.",
    "fields": [
        {"name": "bot_token", "label": "bot token", "secret": True, "help": "https://t.me/BotFather", "placeholder": "123456:ABC…"},
        {"name": "chat_id", "label": "chat", "placeholder": "found automatically"},
    ],
}
_TOKEN = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{20,60}$")


def _url(api, method: str) -> str:
    token = api.need("bot_token").strip()
    if not _TOKEN.match(token):
        raise api.fail("That does not look like a Telegram bot token.")
    return f"https://api.telegram.org/bot{token}/{method}"


def check(api) -> str:
    me = call("GET", _url(api, "getMe"), service="Telegram")["result"]
    if not api.setting("chat_id"):
        updates = call("GET", _url(api, "getUpdates?limit=20"), service="Telegram").get("result", [])
        chats = [u["message"]["chat"] for u in updates if "message" in u]
        if not chats:
            raise api.fail(f"Send any message to @{me['username']} in Telegram, then press Connect again.")
        chat = chats[-1]
        settings = api._cfg["connectors"].setdefault("settings", {}).setdefault(api.connector, {})
        settings["chat_id"] = str(chat["id"])
        api._cfg.save()
        return f"Connected to @{me['username']}; messages go to {chat.get('first_name') or chat.get('title') or 'your chat'}"
    return f"Connected to @{me['username']}"


def register(api) -> None:
    def send(args, ctx):
        call("POST", _url(api, "sendMessage"), body={"chat_id": api.need("chat_id"), "text": args["text"]}, service="Telegram")
        return api.ok("Sent on Telegram.")

    api.tool(name="telegram_send", description="Send a Telegram message to my chat through my bot", risk="destructive",
             permission="browser", run=send, preview=lambda a: f"Send on Telegram: \"{a.get('text', '')[:160]}\"?",
             params={"text": {"type": "string", "maxLength": 4000}}, required=("text",),
             examples=("send me a telegram saying buy milk", "telegram the team that I'm running late"))
