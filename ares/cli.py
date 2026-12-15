"""Entry point.

    python -m ares            typed console
    python -m ares ui         orb in the browser (add --voice to listen for "ARES")
"""
from __future__ import annotations

import argparse
import sys
import threading
import webbrowser

from . import __version__, winutil
from .brain import Brain
from .config import PERMISSIONS, Config
from .core import Engine
from .tools import calendar

HELP = """Commands start with a slash; anything else is sent to ARES.
  /perms                 show the permission switches
  /allow NAME | all      turn a permission on   (%s)
  /deny NAME | all       turn a permission off
  /folders               show allowed folders and the sandbox folder
  /folder PATH           add an allowed folder
  /sandbox PATH          set the sandbox folder for "build me ..."
  /dryrun on|off         show what would happen, change nothing
  /connectors            show connectors (built-in, plugins, MCP)
  /connector on|off NAME enable or disable a connector
  /log                   last 15 actions
  /quit""" % ", ".join(PERMISSIONS)


def build_engine(notify=None) -> Engine:
    engine = Engine(notify=notify)
    engine.brain = Brain(engine.cfg, engine.registry)
    engine.desk.start()
    calendar.restore(engine.ctx)
    return engine


def _slash(engine: Engine, line: str) -> bool:
    """Handle a console command. Returns False to quit."""
    cfg: Config = engine.cfg
    parts = line.split(maxsplit=1)
    command, arg = parts[0].lower(), (parts[1].strip() if len(parts) > 1 else "")
    try:
        if command in ("/quit", "/exit", "/q"):
            return False
        if command == "/help":
            print(HELP)
        elif command == "/perms":
            for name in PERMISSIONS:
                print(f"  {'on ' if cfg.allowed(name) else 'off'}  {name}")
        elif command in ("/allow", "/deny"):
            names = PERMISSIONS if arg == "all" else (arg,)
            for name in names:
                cfg.set_permission(name, command == "/allow")
            print("  ok")
        elif command == "/folders":
            print("  allowed:", ", ".join(cfg["file_roots"]) or "(none)")
            print("  sandbox:", cfg["sandbox_dir"] or "(none)")
        elif command == "/folder":
            cfg.set_roots([*cfg["file_roots"], arg.strip('"')])
            print("  allowed:", ", ".join(cfg["file_roots"]))
        elif command == "/sandbox":
            cfg.set_sandbox(arg.strip('"'))
            print("  sandbox:", cfg["sandbox_dir"])
        elif command == "/dryrun":
            cfg["dry_run"] = arg.lower() == "on"
            cfg.save()
            print("  dry run", "on" if cfg["dry_run"] else "off")
        elif command == "/connectors":
            items = engine.connectors.status()
            if not items:
                print("  No connectors found.")
            for c in items:
                state = "on " if c["enabled"] else "off"
                err = f" (error: {c['error']})" if c.get("error") else ""
                print(f"  {state}  {c['name']} [{c['kind']}]{err} - {c['description']}")
                for t in c.get("tools", []):
                    print(f"       -> {t['name']}: {t['description']}")
        elif command == "/connector":
            subparts = arg.split(maxsplit=1)
            if len(subparts) == 2 and subparts[0] in ("on", "off", "enable", "disable"):
                subcmd, name = subparts[0], subparts[1].strip()
                turn_on = subcmd in ("on", "enable")
                engine.connectors.set_enabled(name, turn_on)
                print(f"  {name} is now {'enabled' if turn_on else 'disabled'}.")
            else:
                print("  Usage: /connector on NAME  or  /connector off NAME")
        elif command == "/log":
            for row in reversed(engine.store.recent_log(15)):
                print(f"  [{row['outcome']}] {row['text']!r} -> {row['tool'] or '-'}: {row['message']}")
        else:
            print("  Unknown command. Type /help.")
    except (KeyError, ValueError) as error:
        print(" ", str(error).strip("'\""))
    return True


def console() -> None:
    winutil.set_console_title("ARES console")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    def notify(event: dict) -> None:
        if event.get("type") == "announce":
            print(f"\nARES: {event['text']}\n> ", end="", flush=True)

    engine = build_engine(notify)
    print(f"ARES {__version__}. Type a command, /help for settings, /quit to leave.")
    if not any(engine.cfg["permissions"].values()):
        print("All permissions are off. Turn some on with /allow NAME (see /help).")
    try:
        while True:
            try:
                line = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            if line.startswith("/"):
                if not _slash(engine, line):
                    break
                continue
            print("ARES:", engine.handle(line).text)
    finally:
        engine.connectors.stop()


def ui(port: int | None, voice_on: bool, open_browser: bool, quit_with_window: bool = False, show_on_wake: bool = False) -> None:
    from .ui.server import Bus, make_server

    bus = Bus()
    def notify(event: dict) -> None:
        bus.publish(event)

    engine = build_engine(notify)
    voice = None
    if voice_on:
        from .voice import VoiceLoop
        voice = VoiceLoop(engine, bus)
        if show_on_wake:
            from .desktop import open_window
            from .config import home
            import time
            def show_chat():
                if time.time() - getattr(engine, "last_ping", 0) > 15:
                    engine.last_ping = time.time()
                    open_window(port or int(engine.cfg["ui"]["port"]), home())
            voice.on_voice_wake = show_chat
        voice.sync()
        engine_announce = engine.announce

        def announce(text: str) -> None:
            engine_announce(text)
            voice.say(text)
        engine.announce = announce
    def prepare() -> None:
        """Start the model engine if it is installed, then load the model so the first request is quick."""
        from .system import Models
        if engine.cfg["llm"]["enabled"] and Models(engine.cfg).start():
            engine.brain._seen = (0.0, False)
            if engine.brain.available():
                engine.brain.warm()

    threading.Thread(target=prepare, daemon=True, name="ares-prepare").start()
    if voice:
        threading.Thread(target=voice.speaker.preload, daemon=True, name="ares-voice-preload").start()
        threading.Thread(target=voice.preload, daemon=True, name="ares-hearing-preload").start()
    port = port or int(engine.cfg["ui"]["port"])
    server, _token = make_server(engine, bus, port, voice)
    if quit_with_window:
        # The ARES window pings every few seconds. When it has been closed, quit completely.
        def watch() -> None:
            import time as _time
            while True:
                _time.sleep(3)
                seen = getattr(engine, "last_ping", None)
                if seen and _time.time() - seen > 12:
                    server.shutdown()
                    return
        threading.Thread(target=watch, daemon=True, name="ares-window-watch").start()
    address = f"http://127.0.0.1:{port}/"
    print(f"ARES is running at {address}  (Ctrl+C to stop)")
    if voice:
        status = voice.status()
        print("Voice:", "listening for ARES" if status["running"] else status["reason"])
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(address,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if voice:
            voice.stop()
        engine.connectors.stop()
        server.server_close()
        from .system import stop_engine
        stop_engine(engine.cfg)                       # free the model, and stop Ollama if ARES started it


def obsidian(path: str | None, off: bool) -> None:
    from .config import Config
    from .store import Store
    from .vault import Vault, register
    store = Store()
    vault = Vault(Config(), store)
    if off:
        vault.disable()
        print("ARES no longer writes to the vault. The notes already there are kept.")
        return
    status = vault.enable(path)
    listed = register(vault.root())
    print(f"Vault: {status['vault']}")
    print(f"About me: {vault.about_path()}")
    print("Obsidian lists the vault." if listed else "Open the folder in Obsidian with \"Open folder as vault\".")
    store.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ares", description="ARES assistant")
    parser.add_argument("--home", help="folder for settings and data (default: the ARES folder in your local app data)")
    sub = parser.add_subparsers(dest="mode")
    web = sub.add_parser("ui", help="orb in the browser")
    web.add_argument("--port", type=int)
    web.add_argument("--voice", action="store_true", help="kept for old shortcuts; voice is on by default")
    web.add_argument("--no-voice", action="store_true", help="typed commands only")
    web.add_argument("--no-browser", action="store_true")
    vault = sub.add_parser("obsidian", help="keep ARES's memory in an Obsidian vault")
    vault.add_argument("--vault", help=r"the vault folder (default: Documents\ARES Vault)")
    vault.add_argument("--off", action="store_true", help="stop writing to the vault (the notes stay)")
    args = parser.parse_args(argv)
    if args.home:
        import os
        os.environ["ARES_HOME"] = args.home
    if args.mode == "ui":
        ui(args.port, not args.no_voice, not args.no_browser)
    elif args.mode == "obsidian":
        obsidian(args.vault, args.off)
    else:
        console()


if __name__ == "__main__":
    main()
