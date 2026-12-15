"""Small JSON-over-HTTPS helper for account connectors. Errors become plain sentences for the user."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..registry import ToolError


def call(method: str, url: str, token: str = "", body: dict | None = None, headers: dict | None = None,
         service: str = "the service", auth: str = "Bearer") -> dict | list:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        "User-Agent": "ARES-assistant", "Accept": "application/json",
        **({"Content-Type": "application/json"} if data else {}),
        **({"Authorization": f"{auth} {token}"} if token else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            raw = reply.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise ToolError(f"{service} did not accept the token. Reconnect the account on the Connectors screen.") from None
        if error.code == 404:
            raise ToolError(f"{service} could not find that. Check the name, and that the token can see it.") from None
        if error.code == 429:
            raise ToolError(f"{service} is rate-limiting requests. Try again in a minute.") from None
        raise ToolError(f"{service} answered {error.code}.") from None
    except OSError:
        raise ToolError(f"I couldn't reach {service}. Check the internet connection.") from None
    return json.loads(raw) if raw else {}
