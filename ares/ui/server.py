"""Local web interface: orb, confirm card, permission screen, log viewer.

Listens on 127.0.0.1 only. Every API call needs the session token that is embedded
in the page, and the Host header must be this server, so another website open in
the browser cannot send commands.
"""
from __future__ import annotations

import hmac
import json
import queue
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .. import system
from ..sessions import folder as sessions_folder
from ..config import PERMISSIONS

STATIC = Path(__file__).parent / "static"
GREETING = ("Hey, I'm ARES. I'm the intelligence behind this laptop. Just talk to me, and I'll take care of the rest. "
            "Let's get you set up.")
GREETING_BUBBLE = "Hey, I'm ARES! Let's get you set up."


class Bus:
    """Fan-out of engine events to every open page."""

    def __init__(self):
        self._subscribers: list[queue.Queue] = []
        self._lock = threading.Lock()

    def publish(self, event: dict) -> None:
        with self._lock:
            for q in list(self._subscribers):
                try:
                    q.put_nowait(event)
                except queue.Full:
                    self._subscribers.remove(q)

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)


_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".ico": "image/x-icon",
          ".json": "application/json; charset=utf-8", ".map": "application/json; charset=utf-8"}


def make_server(engine, bus: Bus, port: int, voice=None) -> tuple[ThreadingHTTPServer, str]:
    token = secrets.token_urlsafe(24)
    models = system.Models(engine.cfg, bus.publish)
    voice_files = system.VoiceDownload(bus.publish)
    guard_files = system.VoiceDownload(bus.publish, files=None, event="guard_download")
    from ..voiceguard import GUARD_FILES, ENROLL_LINES, Guard, ready as guard_ready
    guard_files.files = GUARD_FILES
    guard = voice.guard if voice else Guard(engine.cfg)

    from ..voice import Speaker
    # Speech from this screen (greeting, "Hear it") also tells the orb, so it can caption the words.
    fallback = Speaker(engine.cfg, on_start=lambda text, seconds: bus.publish(
        {"type": "spoken", "text": text, "seconds": seconds}))

    def speak(text: str) -> None:
        (voice.say if voice else fallback.speak)(text)

    def memories() -> dict:
        """What ARES remembers about the owner, for the History page."""
        engine.vault.pull()
        return {"facts": engine.store.facts(), "city": engine.store.recall("home_city") or "",
                "obsidian": engine.vault.status()}

    class Handler(BaseHTTPRequestHandler):
        server_version = "ARES"

        def log_message(self, *args):  # keep the console quiet
            pass

        # ---------------------------------------------------- helpers
        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            return host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def _token_ok(self, query: dict) -> bool:
            given = self.headers.get("X-ARES-Token") or (query.get("token") or [""])[0]
            return hmac.compare_digest(given, token)

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            if not origin:
                return True  # non-browser clients may omit Origin; the per-session token remains required
            from urllib.parse import urlsplit
            parsed = urlsplit(origin)
            return parsed.scheme in ("http", "https") and parsed.netloc.lower() in (
                f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def _send(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
                             "img-src 'self' data: blob:; connect-src 'self'; media-src 'self' blob:")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionError):
                pass                        # the other side stopped reading (for example a quick "is ARES running?" check)

        def _json(self, data, code: int = 200) -> None:
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 100_000:
                raise ValueError("Request body must be between 1 and 100000 bytes.")
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise ValueError("Request body must be valid JSON.") from None
            if not isinstance(data, dict):
                raise ValueError("Request body must be a JSON object.")
            return data

        def _status(self) -> dict:
            status = engine.status()
            status["voice"] = voice.status() if voice else {"available": False, "running": False,
                                                            "reason": "Started without --voice."}
            status["voice"]["tts_voice"] = engine.cfg["voice"].get("tts_voice", "")
            status["setup_done"] = bool(engine.cfg.data.get("setup_done"))
            status["model"] = engine.cfg["llm"]["model"]
            status["theme"] = engine.cfg["ui"].get("theme", "system")
            status["avatar"] = False
            return status

        def _asset(self, name: str) -> None:
            base = (STATIC / "assets").resolve()
            path = (base / name).resolve()
            if base not in path.parents or not path.is_file():
                return self._json({"error": "not found"}, 404)
            self._send(200, path.read_bytes(), _TYPES.get(path.suffix.lower(), "application/octet-stream"))

        # ---------------------------------------------------- GET
        def do_GET(self):
            if not self._host_ok():
                return self._json({"error": "bad host"}, 403)
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            if url.path == "/":
                page = (STATIC / "index.html").read_text(encoding="utf-8").replace("__ARES_TOKEN__", token)
                return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            if url.path.startswith("/assets/"):          # built interface files; they hold no secrets
                return self._asset(url.path[len("/assets/"):])
            if not self._token_ok(query):
                return self._json({"error": "missing token"}, 403)
            if url.path == "/api/ping":
                import time as _time
                engine.last_ping = _time.time()
                return self._json({"ok": True})
            if url.path == "/api/state":
                return self._json(self._status())
            if url.path == "/api/sessions":
                return self._json({"enabled": engine.sessions.enabled(), "folder": str(sessions_folder()),
                                   "sessions": engine.sessions.list()})
            if url.path.startswith("/api/sessions/"):
                try:
                    return self._json(engine.sessions.get(unquote(url.path[len("/api/sessions/"):])))
                except KeyError:
                    return self._json({"error": "That session no longer exists."}, 404)
            if url.path == "/api/intelligence":
                from .. import providers
                llm = engine.cfg["llm"]
                return self._json({
                    "provider": llm.get("provider", "ollama"), "model": llm.get("model", ""),
                    "online": llm.get("online") or None, "use_online": bool(llm.get("use_online")),
                    "local": providers.discover(llm["url"]),
                    "cloud": [{"id": k, "label": v["label"], "keys": v["keys"], "key": providers.key_hint(k)}
                              for k, v in providers.CLOUD.items()]})
            if url.path == "/api/voiceguard":
                from .. import providers
                return self._json({**guard.settings, "ready": guard_ready(), "enrolled": guard.enrolled(),
                                   "enrolling": guard.enrolling, "lines": list(ENROLL_LINES),
                                   "voice_running": bool(voice and voice.status()["running"]),
                                   "download": dict(guard_files.state),
                                   "stt_online_key": bool(providers.load_key("groq"))})
            if url.path == "/api/system":
                info = system.hardware()
                return self._json({"hardware": info, "recommended": system.recommend(info),
                                   "tiers": system.TIERS, "engine": models.status()})
            if url.path == "/api/voices":
                from ..voice import neural_ready
                return self._json({"voices": system.voices(), "natural_ready": neural_ready(),
                                   "download": dict(voice_files.state)})
            if url.path == "/api/log":
                return self._json(engine.store.recent_log(100))
            if url.path == "/api/learning":
                return self._json({"rules": engine.store.all_learned()[:200]})
            if url.path == "/api/memories":
                return self._json(memories())
            if url.path == "/api/connectors/registry":
                from ..connectors import registry_search
                try:
                    return self._json(registry_search((query.get("q") or [""])[0]))
                except OSError:
                    return self._json({"error": "Could not reach the app registry. Check the internet connection."}, 502)
            if url.path == "/api/connectors":
                return self._json(engine.connectors.status())
            if url.path == "/events":
                return self._events()
            self._json({"error": "not found"}, 404)

        def _events(self) -> None:
            q = bus.subscribe()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                while True:
                    try:
                        event = q.get(timeout=15)
                        line = "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
                    except queue.Empty:
                        line = ": keep-alive\n\n"
                    self.wfile.write(line.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionError, OSError):
                pass
            finally:
                bus.unsubscribe(q)

        # ---------------------------------------------------- POST
        def do_POST(self):
            try:
                body = self._body()             # always read the request first, or Windows resets the connection
            except ValueError as error:
                return self._json({"error": str(error)}, 400)
            if not self._host_ok() or not self._origin_ok() or not self._token_ok({}):
                return self._json({"error": "forbidden"}, 403)
            url = urlsplit(self.path)
            try:
                if url.path == "/api/command":
                    text = str(body.get("text") or "")[:500]
                    bus.publish({"type": "heard", "text": text})
                    return self._json(engine.handle(text).to_dict())
                if url.path == "/api/stop":
                    return self._json(engine.stop().to_dict())
                if url.path == "/api/permission":
                    name = str(body.get("name"))
                    if name not in PERMISSIONS:
                        return self._json({"error": "unknown permission"}, 400)
                    engine.cfg.set_permission(name, bool(body.get("value")))
                    if name == "microphone" and voice:
                        voice.sync()
                    return self._json(self._status())
                if url.path == "/api/folders":
                    roots = body.get("roots")
                    if isinstance(roots, list):
                        engine.cfg.set_roots([str(r) for r in roots])
                    if "sandbox" in body:
                        engine.cfg.set_sandbox(str(body.get("sandbox") or ""))
                    return self._json(self._status())
                if url.path == "/api/full_access":
                    # Every switch on, and every personal folder allowed. Windows and program folders stay
                    # out, and passwords, payments and security settings are still refused by the engine.
                    from .. import winutil
                    folders = []
                    for name in winutil.FOLDER_NAMES:
                        try:
                            folder = winutil.known_folder(name)
                            if folder.is_dir():
                                folders.append(str(folder))
                        except Exception:
                            continue
                    engine.cfg.set_roots(folders)
                    engine.cfg.set_sandbox(str(Path.home() / "ARES Projects"))
                    for name in PERMISSIONS:
                        engine.cfg.set_permission(name, True)
                    if voice:
                        voice.sync()
                    return self._json(self._status())
                if url.path == "/api/sessions/delete":
                    try:
                        engine.sessions.delete(str(body.get("id") or ""))
                    except KeyError:
                        return self._json({"error": "That session no longer exists."}, 404)
                    return self._json({"ok": True})
                if url.path == "/api/sessions/enable":
                    engine.sessions.set_enabled(bool(body.get("value")))
                    return self._json({"ok": True})
                if url.path == "/api/sessions/open_folder":
                    import os
                    os.startfile(str(sessions_folder()))
                    return self._json({"ok": True})
                if url.path in ("/api/intelligence/key", "/api/intelligence/forget", "/api/intelligence/models",
                                "/api/intelligence/use"):
                    from .. import providers
                    try:
                        provider = str(body.get("provider") or "")
                        if url.path.endswith("/key"):
                            providers.save_key(provider, str(body.get("key") or ""))
                            return self._json({"models": providers.list_cloud_models(provider), "key": providers.key_hint(provider)})
                        if url.path.endswith("/forget"):
                            providers.forget_key(provider)
                            return self._json({"ok": True})
                        if url.path.endswith("/models"):
                            return self._json({"models": providers.list_cloud_models(provider)})
                        # use: switch ARES's intelligence to this provider and model
                        model = str(body.get("model") or "").strip()[:120]
                        if not model:
                            return self._json({"error": "Choose a model."}, 400)
                        llm = engine.cfg["llm"]
                        if provider in providers.CLOUD:
                            if not providers.load_key(provider):
                                return self._json({"error": "Add the API key first."}, 400)
                            llm.update(online={"provider": provider, "model": model}, use_online=True, enabled=True)
                        else:
                            local = {e["id"]: e for e in providers.discover(llm["url"])}
                            if provider not in local or not local[provider]["running"]:
                                return self._json({"error": "That app is not running."}, 400)
                            llm.update(provider=provider, model=model, enabled=True,
                                       base_url="" if provider == "ollama" else local[provider]["base"])
                        engine.cfg.save()
                        engine.brain.refresh()
                        engine.brain._seen = (0.0, False)
                        return self._json({"ok": True, "provider": provider, "model": model})
                    except providers.ProviderError as error:
                        return self._json({"error": str(error)}, 400)
                if url.path == "/api/voiceguard/download":
                    guard_files.start()
                    return self._json(dict(guard_files.state))
                if url.path == "/api/voiceguard/settings":
                    try:
                        guard.set(body.get("noise_filter"), body.get("owner_only"), body.get("threshold"),
                                  body.get("stt_online"))
                    except ValueError as error:
                        return self._json({"error": str(error)}, 400)
                    return self._json(guard.settings)
                if url.path == "/api/voiceguard/enrol":
                    if not (voice and voice.status()["running"]):
                        return self._json({"error": "Turn the microphone on first."}, 400)
                    try:
                        guard.start_enrolment()
                    except ValueError as error:
                        return self._json({"error": str(error)}, 400)
                    voice.speaker.stop()
                    return self._json({"ok": True})
                if url.path == "/api/voiceguard/cancel":
                    guard.enrolling, guard.samples = False, []
                    return self._json({"ok": True})
                if url.path == "/api/voiceguard/forget":
                    guard.forget()
                    return self._json(guard.settings)
                if url.path in ("/api/learning/export", "/api/learning/import"):
                    from .. import learning
                    from ..registry import ToolError
                    try:
                        if url.path.endswith("export"):
                            path, count = learning.export_pack(engine.store, engine.registry)
                            return self._json({"path": path, "count": count})
                        text = str(body.get("text") or "") or learning.fetch(str(body.get("url") or ""))
                        return self._json({"added": learning.import_pack(engine.store, engine.registry, text)})
                    except (ToolError, OSError) as error:
                        return self._json({"error": str(error)[:200]}, 400)
                if url.path == "/api/learning":
                    return self._json({"rules": engine.store.all_learned()[:200]})
                if url.path == "/api/memories/delete":
                    try:
                        fact_id = int(body.get("id"))
                    except (TypeError, ValueError):
                        return self._json({"error": "Which memory?"}, 400)
                    if not engine.store.delete_fact(fact_id):
                        return self._json({"error": "That memory is already gone."}, 404)
                    return self._json(memories())
                if url.path == "/api/obsidian":
                    from ..vault import register
                    try:
                        if body.get("enabled"):
                            status = engine.vault.enable(str(body.get("vault") or "").strip() or None)
                            register(engine.vault.root())
                        else:
                            engine.vault.disable()
                    except (OSError, ValueError) as error:
                        return self._json({"error": f"Couldn't use that folder: {error}"[:200]}, 400)
                    return self._json(memories())
                if url.path == "/api/memories/city":
                    city = " ".join(str(body.get("city") or "").split())[:60]
                    if city:
                        engine.store.remember("home_city", city.title())
                    else:
                        engine.store.forget_key("home_city")
                    return self._json(memories())
                if url.path == "/api/intelligence/online":
                    engine.cfg["llm"]["use_online"] = bool(body.get("value")) and bool(engine.cfg["llm"].get("online"))
                    engine.cfg.save()
                    engine.brain._seen = (0.0, False)
                    return self._json({"use_online": engine.cfg["llm"]["use_online"]})
                if url.path == "/api/theme":
                    theme = str(body.get("theme") or "")
                    if theme not in ("system", "light", "dark"):
                        return self._json({"error": "Theme must be system, light or dark."}, 400)
                    engine.cfg["ui"]["theme"] = theme
                    engine.cfg.save()
                    return self._json(self._status())
                if url.path == "/api/quit":
                    # Close ARES completely: answer first, then stop serving.
                    self._json({"ok": True})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return None
                if url.path == "/api/engine/install":
                    models.start_install()
                    return self._json(models.status())
                if url.path == "/api/voice/download":
                    voice_files.start()
                    return self._json(dict(voice_files.state))
                if url.path == "/api/microphone/check":
                    if not voice or not voice.status()["running"]:
                        return self._json({"error": "Turn on the microphone first."}, 400)
                    try:
                        return self._json(voice.check_microphone())
                    except ValueError as error:
                        return self._json({"error": str(error)}, 409)
                if url.path == "/api/listen":
                    if not voice or not voice.status()["running"]:
                        return self._json({"error": "Voice is not running."}, 400)
                    voice.wake()
                    return self._json({"ok": True})
                if url.path == "/api/engine/start":
                    models.start()
                    return self._json(models.status())
                if url.path == "/api/model/pull":
                    name = str(body.get("model") or "").strip()
                    if not name or len(name) > 80 or any(c in name for c in " \\\"'<>|&;"):
                        return self._json({"error": "That is not a valid model name."}, 400)
                    models.start_pull(name)
                    return self._json(models.status())
                if url.path == "/api/model/select":
                    models.select(str(body.get("model") or "")[:80])
                    engine.brain._seen = (0.0, False)
                    return self._json(models.status())
                if url.path == "/api/voice":
                    engine.cfg["voice"]["tts_voice"] = str(body.get("name") or "")[:120]
                    engine.cfg.save()
                    return self._json(self._status())
                if url.path == "/api/greet":
                    speak(GREETING)
                    return self._json({"ok": True})
                if url.path == "/api/say":
                    speak(str(body.get("text") or "")[:300])
                    return self._json({"ok": True})
                if url.path == "/api/setup_done":
                    engine.cfg.data["setup_done"] = bool(body.get("value", True))
                    engine.cfg.save()
                    return self._json(self._status())
                if url.path == "/api/dry_run":
                    engine.cfg["dry_run"] = bool(body.get("value"))
                    engine.cfg.save()
                    return self._json(self._status())
                if url.path in ("/api/connectors/configure", "/api/connectors/check", "/api/connectors/disconnect"):
                    name = str(body.get("name") or "")
                    try:
                        if url.path.endswith("configure"):
                            values = body.get("values") if isinstance(body.get("values"), dict) else {}
                            engine.connectors.configure(name, values)
                        elif url.path.endswith("check"):
                            engine.connectors.check(name)
                        else:
                            engine.connectors.disconnect(name)
                    except KeyError as error:
                        return self._json({"error": str(error).strip("'")}, 400)
                    except Exception as error:                   # the account test failed: say why
                        return self._json({"error": str(error)[:240], "connectors": engine.connectors.status()}, 400)
                    return self._json(engine.connectors.status())
                if url.path == "/api/connectors/enable":
                    name = str(body.get("name") or "")
                    value = bool(body.get("value"))
                    engine.connectors.set_enabled(name, value)
                    return self._json(engine.connectors.status())
                if url.path == "/api/connectors/trust":
                    name = str(body.get("name") or "")
                    engine.connectors.trust(name, bool(body.get("value", True)))
                    return self._json(engine.connectors.status())
                if url.path == "/api/connectors/registry/add":
                    entry = body.get("entry") if isinstance(body.get("entry"), dict) else {}
                    try:
                        engine.connectors.add_from_registry(entry)
                    except (ValueError, KeyError) as error:
                        return self._json({"error": str(error).strip("'")}, 400)
                    return self._json(engine.connectors.status())
                if url.path == "/api/connectors/mcp/add":
                    name = str(body.get("name") or "")
                    command = str(body.get("command") or "")
                    engine.connectors.add_mcp(name, command)
                    return self._json(engine.connectors.status())
                if url.path == "/api/connectors/mcp/remove":
                    name = str(body.get("name") or "")
                    engine.connectors.remove_mcp(name)
                    return self._json(engine.connectors.status())
            except (ValueError, KeyError) as error:
                return self._json({"error": str(error)}, 400)
            self._json({"error": "not found"}, 404)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    publish = engine.notify

    def notify(event: dict) -> None:
        publish(event)
        if event.get("type") == "response" and event.get("tool") == "quit_ares" and event.get("kind") == "done":
            # Let the HTTP response and the spoken "Closing ARES now" finish first.
            threading.Timer(4.0, server.shutdown).start()

    engine.notify = notify
    return server, token
