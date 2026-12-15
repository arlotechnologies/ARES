"""Email on your real account (Gmail, Outlook, Yahoo, Zoho...) through IMAP and SMTP with an app password.

Without an account it can still open a draft in Gmail or the default mail app. Reading uses PEEK, so
messages stay unread. Mail content is only read out to you; ARES never treats it as instructions.
"""
from __future__ import annotations

import email
import email.utils
import imaplib
import re
import smtplib
import ssl
import urllib.parse
import webbrowser
from email.header import decode_header, make_header
from email.message import EmailMessage

CONNECTOR = {
    "name": "gmail",
    "title": "Email",
    "description": "Read your unread mail and send email from your own account.",
    "note": "Gmail needs an app password (Google Account, Security, App passwords). Outlook and others work the same way.",
    "fields": [
        {"name": "address", "label": "email address", "placeholder": "you@gmail.com"},
        {"name": "app_password", "label": "app password", "secret": True, "help": "https://myaccount.google.com/apppasswords",
         "placeholder": "16-letter app password"},
        {"name": "imap_host", "label": "incoming server", "default": "imap.gmail.com"},
        {"name": "smtp_host", "label": "outgoing server", "default": "smtp.gmail.com"},
    ],
}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _imap(api):
    try:
        box = imaplib.IMAP4_SSL(api.setting("imap_host"), 993, ssl_context=ssl.create_default_context(), timeout=20)
        box.login(api.need("address"), api.need("app_password").replace(" ", ""))
        return box
    except imaplib.IMAP4.error:
        raise api.fail("The mail server did not accept the address and app password.") from None
    except OSError:
        raise api.fail("I couldn't reach the mail server. Check the internet connection and the server name.") from None


def check(api) -> str:
    box = _imap(api)
    box.logout()
    return f"Connected as {api.setting('address')}"


def _header(value) -> str:
    return str(make_header(decode_header(value or ""))).strip()


def register(api) -> None:
    def unread(args, ctx):
        box = _imap(api)
        try:
            box.select("INBOX", readonly=True)
            _, found = box.search(None, "UNSEEN")
            ids = found[0].split()
            if not ids:
                return api.ok("No unread email.", data=[])
            latest = []
            for message_id in reversed(ids[-5:]):
                _, parts = box.fetch(message_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
                head = email.message_from_bytes(parts[0][1])
                sender = email.utils.parseaddr(_header(head.get("From")))
                latest.append({"from": sender[0] or sender[1], "subject": _header(head.get("Subject")) or "(no subject)"})
        finally:
            box.logout()
        spoken = "; ".join(f"from {m['from']}: {m['subject']}" for m in latest)
        return api.ok(f"{len(ids)} unread email{'s' if len(ids) != 1 else ''}. Latest {spoken}"[:900], data=latest)

    def send(args, ctx):
        to = args["to"].strip()
        if not _EMAIL.match(to):
            raise api.fail("I need a full email address to send to.")
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = api.need("address"), to, args.get("subject", "")
        message.set_content(args["body"])
        try:
            with smtplib.SMTP_SSL(api.setting("smtp_host"), 465, context=ssl.create_default_context(), timeout=30) as server:
                server.login(api.need("address"), api.need("app_password").replace(" ", ""))
                server.send_message(message)
        except smtplib.SMTPAuthenticationError:
            raise api.fail("The mail server did not accept the address and app password.") from None
        except (smtplib.SMTPException, OSError) as error:
            raise api.fail(f"The email was not sent: {str(error)[:120]}") from None
        return api.ok(f"Sent to {to}.")

    def compose(args, ctx):
        to, subject, body = (args.get(k, "").strip() for k in ("to", "subject", "body"))
        webbrowser.open("https://mail.google.com/mail/?view=cm&fs=1&to=" + urllib.parse.quote(to)
                        + "&su=" + urllib.parse.quote(subject) + "&body=" + urllib.parse.quote(body))
        return api.ok("The draft is open in Gmail for you to check and send.")

    text = {"type": "string", "maxLength": 4000}
    api.tool(name="email_unread", description="Read who my unread emails are from and their subjects", risk="read_only",
             permission="browser", run=unread, preview=lambda a: "Check your unread email?",
             examples=("any new emails", "check my mail", "read my unread emails"))
    api.tool(name="email_send", description="Send an email from my account", risk="destructive", permission="browser",
             run=send, preview=lambda a: f"Send an email to {a.get('to')} — \"{a.get('subject', '')}\": {a.get('body', '')[:120]}",
             params={"to": {"type": "string", "maxLength": 200}, "subject": {"type": "string", "maxLength": 200}, "body": text},
             required=("to", "body"), examples=("email ravi@example.com saying the report is ready",))
    api.tool(name="gmail_compose", description="Open a draft email in Gmail without sending it", risk="reversible",
             permission="browser", run=compose, preview=lambda a: f"Open a Gmail draft to {a.get('to') or 'nobody yet'}?",
             params={"to": {"type": "string", "maxLength": 200}, "subject": {"type": "string", "maxLength": 200}, "body": text},
             examples=("draft an email to my boss",))
