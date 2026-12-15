"""Discord connector: send quick webhook alerts, open Discord channels or app."""
from __future__ import annotations

import json
import urllib.request
import webbrowser

CONNECTOR = {
    "name": "discord",
    "title": "Discord",
    "description": "Post messages to Discord channels via Webhook or launch Discord.",
    "note": "Can trigger Discord webhooks directly or open Discord in browser/app.",
    "fields": [{"name": "webhook_url", "label": "channel webhook", "secret": True,
                "help": "https://support.discord.com/hc/en-us/articles/228383668",
                "placeholder": "https://discord.com/api/webhooks/…"}],
}


def register(api) -> None:
    def post_webhook(args, ctx):
        url = (args.get("webhook_url") or api.need("webhook_url")).strip()
        content = args["content"].strip()
        if not url.startswith("https://discord.com/api/webhooks/"):
            raise api.fail("Invalid Discord webhook URL.")
        payload = json.dumps({"content": content}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"User-Agent": "ARES-Assistant/1.0", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    return api.ok(f"Sent message to Discord: \"{content[:60]}\"")
                raise api.fail(f"Discord returned status {resp.status}")
        except Exception as err:
            raise api.fail(f"Failed to send to Discord: {err}")

    def open_discord(args, ctx):
        channel = args.get("server_or_channel", "").strip()
        if channel:
            webbrowser.open(f"https://discord.com/channels/@me")
        else:
            webbrowser.open("discord://")
        return api.ok("Opened Discord.")

    api.tool(
        name="discord_send",
        description="Send a message to a Discord channel via incoming webhook",
        risk="destructive",
        permission="browser",
        run=post_webhook,
        preview=lambda a: f"Send \"{a.get('content', '')[:60]}\" to Discord?",
        params={"webhook_url": {"type": "string", "maxLength": 300}, "content": {"type": "string", "maxLength": 2000}},
        required=("content",),
        examples=("post alert to discord webhook", "send build complete to discord"),
    )

    api.tool(
        name="discord_open",
        description="Open Discord app or web interface",
        risk="read_only",
        permission="apps",
        run=open_discord,
        preview=lambda a: "Open Discord?",
        params={"server_or_channel": {"type": "string", "maxLength": 100}},
        required=(),
        examples=("open discord", "launch discord app"),
    )


def check(api) -> str:
    import json
    import urllib.request
    url = api.need("webhook_url").strip()
    if not url.startswith("https://discord.com/api/webhooks/"):
        raise api.fail("That is not a Discord webhook address.")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ARES-assistant"}), timeout=15) as reply:
        hook = json.loads(reply.read().decode("utf-8"))
    return f"Connected to the {hook.get('name', 'webhook')} webhook"

