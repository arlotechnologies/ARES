"""Connector engine: how other apps and services plug into ARES.

Three kinds of connector, all ending up as ordinary tools in the registry, so every call
still passes through the safety layer (confirmation, log, limits):

- built-in   modules in ares/builtin_connectors (WhatsApp, spreadsheets, ...)
- plugin     a Python file the user drops into <ARES home>/plugins. It is only imported
             (that is, only runs) after the user switches it on.
- mcp        any Model Context Protocol server, started as a local process. This is the open
             standard most apps already publish connectors for.

A plugin or built-in module looks like this:

    CONNECTOR = {"name": "notes", "title": "Notes", "description": "..."}

    def register(api):
        api.tool(name="notes_add", description="...", risk="reversible",
                 params={"text": {"type": "string"}}, required=("text",),
                 preview=lambda a: f"Add the note {a['text']}?",
                 run=lambda a, ctx: api.ok("Added."))

Results from connectors are data shown to the user. They are never fed back to the model
as instructions.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import pkgutil
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

from . import __version__
from .avatars import spec as avatar_spec
from .config import home
from .registry import Result, Risk, Tool, ToolError

_NAME = re.compile(r"^[a-z][a-z0-9_]{1,30}$")


def secret_target(connector: str, field: str) -> str:
    return f"ARES:conn:{connector}:{field}"


REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"


def registry_search(query: str, limit: int = 12) -> list[dict]:
    """Apps from the official MCP registry that ARES can run on this laptop (npm or Python packages)."""
    import urllib.parse
    import urllib.request
    url = f"{REGISTRY}?search={urllib.parse.quote(query.strip()[:60])}&limit=40"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ARES"}), timeout=15) as reply:
        data = json.loads(reply.read().decode("utf-8"))
    found: dict[str, dict] = {}
    for item in data.get("servers", []):
        server = item.get("server", item)
        for package in server.get("packages") or []:
            if (package.get("transport") or {}).get("type") != "stdio":
                continue
            kind, ident, version = package.get("registryType"), package.get("identifier", ""), package.get("version", "")
            if kind == "npm":
                command = ["npx", "-y", f"{ident}@{version}" if version else ident]
            elif kind == "pypi":
                command = ["uvx", f"{ident}=={version}" if version else ident]
            else:
                continue
            env = [{"name": e.get("name", ""), "label": e.get("name", ""), "help": (e.get("description") or "")[:200],
                    "secret": bool(e.get("isSecret")) or any(w in e.get("name", "").upper() for w in ("TOKEN", "KEY", "SECRET", "PASSWORD")),
                    "required": bool(e.get("isRequired"))}
                   for e in package.get("environmentVariables") or [] if re.match(r"^[A-Z][A-Z0-9_]{1,60}$", e.get("name", ""))]
            found[server.get("name", ident)] = {
                "id": server.get("name", ident), "title": server.get("title") or server.get("name", ident).split("/")[-1],
                "description": (server.get("description") or "")[:240], "version": server.get("version", ""),
                "repository": (server.get("repository") or {}).get("url", ""), "command": command, "env": env,
                "runtime": "Node.js" if kind == "npm" else "Python (uv)",
                "runtime_ready": shutil.which(command[0]) is not None}
            break
    return list(found.values())[:limit]
MAX_MCP_TOOLS = 25


def plugins_dir() -> Path:
    path = home() / "plugins"
    path.mkdir(parents=True, exist_ok=True)
    return path


class ConnectorAPI:
    """What a connector module is given to register its tools."""

    def __init__(self, connector: str, registry, added: list[str], cfg=None, fields: tuple = ()):
        self.connector, self._registry, self._added = connector, registry, added
        self._cfg, self._fields = cfg, {f["name"]: f for f in fields}

    def setting(self, field: str) -> str:
        """An account setting the user entered on the Connectors screen ("" when not set).
        Secret ones (tokens, passwords) live in Windows Credential Manager, the rest in the config."""
        spec = self._fields.get(field)
        if spec is None:
            raise KeyError(field)
        if spec.get("secret"):
            from .providers import read_secret
            return read_secret(secret_target(self.connector, field)) or ""
        return str(((self._cfg.data.get("connectors") or {}).get("settings") or {}).get(self.connector, {}).get(field, "")
                   if self._cfg else "") or spec.get("default", "")

    def need(self, field: str) -> str:
        """Like setting(), but tells the user to connect the account when it is missing."""
        value = self.setting(field)
        if not value:
            title = self._fields[field].get("label", field)
            raise ToolError(f"Connect your account first: add the {title} on the Connectors screen.")
        return value

    @staticmethod
    def ok(message: str, data=None, undo: dict | None = None) -> Result:
        return Result(True, message, undo=undo, data=data)

    @staticmethod
    def fail(message: str) -> ToolError:
        return ToolError(message)

    def tool(self, *, name: str, description: str, run, preview, risk: str = "reversible",
             params: dict | None = None, required: tuple = (), path_params: tuple = (),
             examples: tuple = (), permission: str | None = None, resolve: Callable | None = None,
             count: Callable | None = None) -> None:
        if not _NAME.match(name):
            raise ValueError(f"Bad tool name: {name}")
        tier = Risk(risk)
        if tier is Risk.FORBIDDEN:
            raise ValueError("A connector cannot register a forbidden tool")
        self._registry.register(Tool(
            name=name, description=description[:200], risk=tier, permission=permission, run=run,
            preview=preview, params=params or {}, required=tuple(required), path_params=tuple(path_params),
            examples=tuple(examples) or (description,), resolve=resolve, count=count))
        self._added.append(name)


# ---------------------------------------------------------------- MCP client (stdio transport)
class McpServer:
    """A Model Context Protocol server running as a local child process."""

    def __init__(self, name: str, command: list[str], env: dict | None = None):
        self.name, self.command, self.env = name, command, env or {}
        self._process: subprocess.Popen | None = None
        self._pending: dict[int, queue.Queue] = {}
        self._next = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        exe = shutil.which(self.command[0]) or self.command[0]
        self._process = subprocess.Popen(
            [exe, *self.command[1:]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**os.environ, **self.env},
            creationflags=0x08000000 if sys.platform == "win32" else 0)
        threading.Thread(target=self._read, daemon=True, name=f"ares-mcp-{self.name}").start()
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "ARES", "version": __version__}}, timeout=30)
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, message: dict) -> None:
        if not self._process or self._process.poll() is not None:
            raise ToolError(f"The {self.name} connector is not running.")
        self._process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        self._process.stdin.flush()

    def _read(self) -> None:
        process = self._process
        for raw in process.stdout:
            try:
                message = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            waiter = self._pending.pop(message.get("id"), None) if isinstance(message, dict) else None
            if waiter:
                waiter.put(message)
        for waiter in list(self._pending.values()):      # the process ended: wake everyone waiting
            waiter.put({"error": {"message": "the connector stopped"}})

    def request(self, method: str, params: dict | None = None, timeout: float = 60):
        with self._lock:
            self._next += 1
            call_id = self._next
            waiter: queue.Queue = queue.Queue()
            self._pending[call_id] = waiter
            self._send({"jsonrpc": "2.0", "id": call_id, "method": method, "params": params or {}})
        try:
            reply = waiter.get(timeout=timeout)
        except queue.Empty:
            self._pending.pop(call_id, None)
            raise ToolError(f"The {self.name} connector did not answer in time.") from None
        if reply.get("error"):
            raise ToolError(f"{self.name}: {str(reply['error'].get('message', 'failed'))[:200]}")
        return reply.get("result") or {}

    def tools(self) -> list[dict]:
        return list(self.request("tools/list", timeout=30).get("tools") or [])[:MAX_MCP_TOOLS]

    def call(self, tool: str, arguments: dict) -> str:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        text = " ".join(str(part.get("text", "")) for part in result.get("content") or []
                        if isinstance(part, dict) and part.get("type") == "text").strip()
        if result.get("isError"):
            raise ToolError(text[:300] or f"{self.name} reported an error.")
        return text

    def stop(self) -> None:
        process, self._process = self._process, None
        if not process:
            return
        if process.poll() is None:
            process.kill()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        for pipe in (process.stdin, process.stdout, process.stderr):
            if pipe:
                pipe.close()


def _simple_params(schema: dict) -> tuple[dict, tuple]:
    """Keep the parts of an MCP input schema that ARES validates; pass the rest through."""
    params = {}
    for key, spec in (schema.get("properties") or {}).items():
        if not isinstance(spec, dict) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$", key):
            continue
        kind = spec.get("type")
        clean = {"type": kind} if kind in ("string", "integer", "number", "boolean") else {"type": "any"}
        if kind == "array":
            clean = {"type": "array", "items": {"type": "any"}}
        if isinstance(spec.get("enum"), list) and kind == "string":
            clean["enum"] = spec["enum"]
        params[key] = clean
    required = tuple(k for k in schema.get("required") or [] if k in params)
    return params, required


# ---------------------------------------------------------------- the engine
class Connectors:
    def __init__(self, cfg, registry, on_change=None):
        self.cfg, self.registry = cfg, registry
        self.on_change = on_change or (lambda: None)
        self._tools: dict[str, list[str]] = {}        # connector -> tool names it registered
        self._errors: dict[str, str] = {}
        self._servers: dict[str, McpServer] = {}
        self.cfg.data.setdefault("connectors", {"enabled": {}, "mcp": {}})
        self.cfg["connectors"].setdefault("enabled", {})
        self.cfg["connectors"].setdefault("mcp", {})

    # ------------------------------------------------------------ discovery
    def _builtin(self) -> dict[str, dict]:
        from . import builtin_connectors
        found = {}
        for item in pkgutil.iter_modules(builtin_connectors.__path__):
            module = importlib.import_module(f"{builtin_connectors.__name__}.{item.name}")
            info = dict(getattr(module, "CONNECTOR", {}))
            if info.get("name"):
                found[info["name"]] = {**info, "kind": "built-in", "module": module}
        return found

    def _plugins(self) -> dict[str, dict]:
        found = {}
        for path in sorted(plugins_dir().glob("*.py")):
            name = path.stem.lower()
            if _NAME.match(name):
                found[name] = {"name": name, "title": path.stem, "kind": "plugin", "path": path,
                               "description": f"Plugin file {path.name}. It runs on this computer when switched on."}
        return found

    def _mcp(self) -> dict[str, dict]:
        return {name: {"name": name, "title": spec.get("title") or name, "kind": "mcp", "command": spec.get("command") or [],
                       "fields": spec.get("env") or [], "note": spec.get("repository", ""),
                       "description": spec.get("description") or "Connector process: " + " ".join(spec.get("command") or [])[:120]}
                for name, spec in self.cfg["connectors"]["mcp"].items()}

    def _all(self) -> dict[str, dict]:
        return {**self._builtin(), **self._plugins(), **self._mcp()}

    def enabled(self, name: str) -> bool:
        return bool(self.cfg["connectors"]["enabled"].get(name))

    # ------------------------------------------------------------ loading
    def load(self) -> None:
        """Register the tools of every connector that is switched on."""
        for name, info in self._all().items():
            if self.enabled(name) and info["kind"] == "built-in" and name not in self._tools:
                self._load_one(name, info)

    def _load_one(self, name: str, info: dict) -> None:
        added: list[str] = []
        self._errors.pop(name, None)
        try:
            if info["kind"] == "mcp":
                self._load_mcp(name, info, added)
            else:
                module = info.get("module")
                if module is None:                         # a plugin file: importing it runs it
                    spec = importlib.util.spec_from_file_location(f"ares_plugin_{name}", info["path"])
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)
                module.register(self._api(name, module, added))
        except Exception as error:
            for tool in added:
                self.registry.unregister(tool)
            added.clear()
            server = self._servers.pop(name, None)
            if server:
                server.stop()
            self._errors[name] = str(error)[:300] or error.__class__.__name__
        self._tools[name] = added

    def _load_mcp(self, name: str, info: dict, added: list[str]) -> None:
        if not info["command"]:
            raise ValueError("No command is set for this connector.")
        env = {}
        settings = self.cfg["connectors"].get("settings", {}).get(name, {})
        from .providers import read_secret
        for field in info.get("fields", ()):
            value = read_secret(secret_target(name, field["name"])) if field.get("secret") else settings.get(field["name"], "")
            if value:
                env[field["name"]] = value
            elif field.get("required"):
                raise ValueError(f"Add the {field['name']} setting first (Connect account).")
        server = McpServer(name, list(info["command"]), env)
        try:
            server.start()
        except Exception:
            # start() may have spawned a child before initialize failed.
            server.stop()
            raise
        self._servers[name] = server
        api = ConnectorAPI(name, self.registry, added)
        for spec in server.tools():
            raw = str(spec.get("name", ""))
            tool_name = re.sub(r"[^a-z0-9_]", "_", f"{name}_{raw}".lower())[:31]
            if not _NAME.match(tool_name) or tool_name in self.registry:
                continue
            params, required = _simple_params(spec.get("inputSchema") or {})
            hints = spec.get("annotations") or {}
            # A connector's own claim that a tool is harmless is not trusted: every call is confirmed.
            risk = "destructive" if hints.get("destructiveHint") is True else "reversible"

            def run(args, ctx, _raw=raw, _server=server):
                return Result(True, (_server.call(_raw, args) or "Done.")[:1500])

            def preview(args, _raw=raw):
                detail = ", ".join(f"{k}: {str(v)[:60]}" for k, v in args.items())
                return f"Use {name} to {_raw.replace('_', ' ')}" + (f" ({detail})?" if detail else "?")

            api.tool(name=tool_name, description=str(spec.get("description") or raw)[:200],
                     run=run, preview=preview, risk=risk, params=params, required=required)

    def _api(self, name: str, module, added: list[str]) -> ConnectorAPI:
        info = getattr(module, "CONNECTOR", {}) or {}
        return ConnectorAPI(name, self.registry, added, self.cfg, tuple(info.get("fields", ())))

    def configure(self, name: str, values: dict) -> str:
        """Save account settings for a connector, then test them. Returns what the test said."""
        info = self._all().get(name)
        if not info or not info.get("fields"):
            raise KeyError(f"{name} has no account settings")
        from .providers import store_secret
        settings = self.cfg["connectors"].setdefault("settings", {}).setdefault(name, {})
        for field in info["fields"]:
            raw = values.get(field["name"])
            if raw is None or (field.get("secret") and not str(raw).strip()):
                continue                                   # keep a stored secret when the box is left empty
            value = str(raw).strip()[:500]
            if field.get("secret"):
                store_secret(secret_target(name, field["name"]), value)
            else:
                settings[field["name"]] = value
        self.cfg.save()
        if info["kind"] == "mcp":                          # restart it with the new settings if it is on
            if self.enabled(name):
                self.set_enabled(name, True)
                if self._errors.get(name):
                    raise ValueError(self._errors[name])
            return "Saved"
        return self.check(name)

    def check(self, name: str) -> str:
        info = self._builtin().get(name) or {}
        module = info.get("module")
        accounts = self.cfg["connectors"].setdefault("accounts", {})
        if module is None or not hasattr(module, "check"):
            return ""
        try:
            message = str(module.check(self._api(name, module, [])))[:200]
            accounts[name] = {"ok": True, "message": message}
        except Exception as error:
            message = str(error)[:200] or "The account could not be reached."
            accounts[name] = {"ok": False, "message": message}
        self.cfg.save()
        if not accounts[name]["ok"]:
            raise ValueError(message)
        return message

    def disconnect(self, name: str) -> None:
        info = self._all().get(name) or {}
        from .providers import delete_secret
        for field in info.get("fields", ()):
            if field.get("secret"):
                delete_secret(secret_target(name, field["name"]))
        self.cfg["connectors"].get("settings", {}).pop(name, None)
        self.cfg["connectors"].get("accounts", {}).pop(name, None)
        self.cfg.save()

    def _unload(self, name: str) -> None:
        for tool in self._tools.pop(name, []):
            self.registry.unregister(tool)
        server = self._servers.pop(name, None)
        if server:
            server.stop()
        self._errors.pop(name, None)

    # ------------------------------------------------------------ changes (from the Connectors screen only)
    def set_enabled(self, name: str, value: bool) -> None:
        known = self._all()
        if name not in known:
            raise KeyError(f"Unknown connector: {name}")
        if value and known[name]["kind"] != "built-in" and not self.cfg["connectors"].get("trusted", {}).get(name):
            raise ValueError("Review the connector source and command, then explicitly trust it before enabling.")
        self.cfg["connectors"]["enabled"][name] = bool(value)
        self.cfg.save()
        self._unload(name)
        if value:
            self._load_one(name, known[name])
        self.on_change()

    def trust(self, name: str, value: bool = True) -> None:
        info = self._all().get(name)
        if not info or info["kind"] == "built-in":
            raise KeyError(f"Unknown third-party connector: {name}")
        trusted = self.cfg["connectors"].setdefault("trusted", {})
        trusted[name] = bool(value)
        if not value:
            self.set_enabled(name, False)
        self.cfg.save()

    def trust_details(self, name: str) -> dict:
        info = self._all().get(name)
        if not info or info["kind"] == "built-in":
            raise KeyError(f"Unknown third-party connector: {name}")
        command = info.get("command") or [str(info.get("path", ""))]
        return {"name": name, "kind": info["kind"], "source": info.get("repository") or str(info.get("path", "local plugin")),
                "command": command, "warning": "Runs with your Windows account permissions. ARES folder permissions do not sandbox connector code."}

    def add_from_registry(self, entry: dict) -> str:
        """Add an app found in the MCP registry. It stays off until the user switches it on."""
        name = re.sub(r"[^a-z0-9_]", "_", entry["id"].split("/")[-1].lower())[:24].strip("_") or "app"
        if not name[0].isalpha():
            name = "app_" + name
        base, n = name, 2
        while name in self._all():
            name, n = f"{base}_{n}", n + 1
        command = [str(c) for c in entry.get("command", [])][:6]
        if not command or command[0] not in ("npx", "uvx"):
            raise ValueError("Only npm and Python packages from the registry can be added.")
        self.cfg["connectors"]["mcp"][name] = {
            "command": command, "title": str(entry.get("title", name))[:60], "description": str(entry.get("description", ""))[:240],
            "repository": str(entry.get("repository", ""))[:200],
            "env": [{"name": e["name"], "label": e["name"], "help": str(e.get("help", ""))[:200], "secret": bool(e.get("secret")),
                     "required": bool(e.get("required"))} for e in entry.get("env", []) if re.match(r"^[A-Z][A-Z0-9_]{1,60}$", e.get("name", ""))],
        }
        self.cfg["connectors"]["enabled"][name] = False
        self.cfg.save()
        return name

    def add_mcp(self, name: str, command: str) -> None:
        name = name.strip().lower()
        if not _NAME.match(name):
            raise ValueError("Use a short name with lowercase letters, digits or underscores.")
        if name in self._all():
            raise ValueError("A connector with that name already exists.")
        parts = shlex.split(command.strip(), posix=sys.platform != "win32")
        parts = [p.strip('"') for p in parts]
        if not parts:
            raise ValueError("Enter the command that starts the connector.")
        self.cfg["connectors"]["mcp"][name] = {"command": parts}
        self.cfg["connectors"]["enabled"][name] = False
        self.cfg.save()

    def remove_mcp(self, name: str) -> None:
        if name not in self.cfg["connectors"]["mcp"]:
            raise KeyError(f"Unknown connector: {name}")
        self._unload(name)
        self.cfg["connectors"]["mcp"].pop(name, None)
        self.cfg["connectors"]["enabled"].pop(name, None)
        self.cfg.save()
        self.on_change()

    def owner(self, tool: str) -> str | None:
        """The connector a tool belongs to (None for ARES's own tools)."""
        return next((name for name, tools in self._tools.items() if tool in tools), None)

    def stop(self) -> None:
        for server in self._servers.values():
            server.stop()

    # ------------------------------------------------------------ for the screen
    def _fields_status(self, name: str, info: dict) -> list[dict]:
        out = []
        settings = self.cfg["connectors"].get("settings", {}).get(name, {})
        for field in info.get("fields", ()):
            if field.get("secret"):
                from .providers import read_secret
                is_set = bool(read_secret(secret_target(name, field["name"])))
                value = ""
            else:
                value = settings.get(field["name"], field.get("default", ""))
                is_set = bool(value)
            out.append({"name": field["name"], "label": field.get("label", field["name"]), "secret": bool(field.get("secret")),
                        "help": field.get("help", ""), "placeholder": field.get("placeholder", ""), "set": is_set, "value": value})
        return out

    def status(self) -> list[dict]:
        out = []
        for name, info in self._all().items():
            tools = []
            for tool_name in self._tools.get(name, []):
                tool = self.registry.get(tool_name)
                tools.append({"name": tool.name, "description": tool.description, "risk": tool.risk.value})
            out.append({"name": name, "title": info.get("title") or name, "kind": info["kind"],
                        "description": info.get("description", ""), "note": info.get("note", ""),
                        "enabled": self.enabled(name), "trusted": bool(self.cfg["connectors"].get("trusted", {}).get(name)) if info["kind"] != "built-in" else True,
                        "error": self._errors.get(name, ""), "tools": tools,
                        "avatar": avatar_spec(name), "fields": self._fields_status(name, info), "account": self.cfg["connectors"].get("accounts", {}).get(name)})
        return out
