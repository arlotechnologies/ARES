import csv
import unittest
from unittest.mock import patch
from pathlib import Path

from ares.connectors import Connectors, _simple_params, plugins_dir
from ares.registry import Risk, ToolError
from .helpers import EngineCase


class ConnectorsTest(EngineCase):
    def test_builtin_discovery(self):
        c = self.engine.connectors
        builtins = c._builtin()
        self.assertIn("sheets", builtins)
        self.assertIn("whatsapp", builtins)
        self.assertIn("spotify", builtins)
        self.assertIn("youtube", builtins)
        self.assertIn("github", builtins)
        self.assertIn("maps", builtins)
        self.assertIn("gmail", builtins)
        self.assertIn("notion", builtins)
        self.assertIn("discord", builtins)
        self.assertIn("twitter", builtins)
        self.assertIn("linkedin", builtins)
        self.assertIn("google_meet", builtins)
        self.assertEqual(builtins["sheets"]["kind"], "built-in")
        self.assertEqual(builtins["whatsapp"]["kind"], "built-in")
        self.assertEqual(builtins["spotify"]["kind"], "built-in")

    def test_enable_disable_sheets(self):
        c = self.engine.connectors
        self.assertNotIn("sheet_add_row", self.engine.registry)
        self.assertNotIn("sheet_read", self.engine.registry)

        c.set_enabled("sheets", True)
        self.assertIn("sheet_add_row", self.engine.registry)
        self.assertIn("sheet_read", self.engine.registry)
        self.assertTrue(c.enabled("sheets"))

        status = c.status()
        sheets_status = next(s for s in status if s["name"] == "sheets")
        self.assertTrue(sheets_status["enabled"])
        self.assertEqual(len(sheets_status["tools"]), 2)

        c.set_enabled("sheets", False)
        self.assertNotIn("sheet_add_row", self.engine.registry)
        self.assertNotIn("sheet_read", self.engine.registry)
        self.assertFalse(c.enabled("sheets"))

    def test_sheets_add_and_read(self):
        c = self.engine.connectors
        c.set_enabled("sheets", True)

        tool_add = self.engine.registry.get("sheet_add_row")
        tool_read = self.engine.registry.get("sheet_read")

        sheet_path = self.root / "expenses.csv"
        # Test preview
        preview = tool_add.preview({"sheet": str(sheet_path), "values": ["tea", 50]})
        self.assertIn("expenses.csv", preview)
        self.assertIn("tea, 50", preview)

        # Test add_row
        res = tool_add.run({"sheet": str(sheet_path), "values": ["tea", 50]}, self.engine.ctx)
        self.assertTrue(res.ok)
        self.assertTrue(sheet_path.exists())

        # Test read
        res_read = tool_read.run({"sheet": str(sheet_path)}, self.engine.ctx)
        self.assertTrue(res_read.ok)
        self.assertIn("tea", res_read.message)
        self.assertEqual(res_read.data, [["tea", "50"]])

    def test_whatsapp_tool(self):
        c = self.engine.connectors
        c.set_enabled("whatsapp", True)
        tool = self.engine.registry.get("whatsapp_message")
        self.assertEqual(tool.risk, Risk.REVERSIBLE)

        preview = tool.preview({"phone": "919876543210", "text": "hello"})
        self.assertIn("919876543210", preview)
        self.assertIn("hello", preview)

        with patch("webbrowser.open") as mock_open:
            res = tool.run({"phone": "+91 98765 43210", "text": "on my way"}, self.engine.ctx)
            self.assertTrue(res.ok)
            mock_open.assert_called_once_with("https://wa.me/919876543210?text=on%20my%20way")

        # Invalid phone should fail
        with self.assertRaises(ToolError):
            tool.run({"phone": "123", "text": "test"}, self.engine.ctx)

    def test_plugin_loading(self):
        pdir = plugins_dir()
        plugin_file = pdir / "sample_plugin.py"
        plugin_code = '''
CONNECTOR = {"name": "sample_plugin", "title": "Sample", "description": "A sample plugin"}

def register(api):
    api.tool(name="sample_hello", description="Say hello", risk="read_only",
             params={"who": {"type": "string"}}, required=("who",),
             preview=lambda a: f"Greet {a['who']}?",
             run=lambda a, ctx: api.ok(f"Hello, {a['who']}!"))
'''
        plugin_file.write_text(plugin_code, encoding="utf-8")
        try:
            c = self.engine.connectors
            plugins = c._plugins()
            self.assertIn("sample_plugin", plugins)

            c.trust("sample_plugin")
            c.set_enabled("sample_plugin", True)
            self.assertIn("sample_hello", self.engine.registry)
            tool = self.engine.registry.get("sample_hello")
            res = tool.run({"who": "World"}, self.engine.ctx)
            self.assertEqual(res.message, "Hello, World!")

            c.set_enabled("sample_plugin", False)
            self.assertNotIn("sample_hello", self.engine.registry)
        finally:
            plugin_file.unlink(missing_ok=True)

    def test_simple_params_translation(self):
        schema = {
            "type": "object",
            "properties": {
                "name": {"type": "string", "maxLength": 50},
                "count": {"type": "integer"},
                "rating": {"type": "number"},
                "active": {"type": "boolean"},
                "category": {"type": "string", "enum": ["A", "B"]},
                "tags": {"type": "array", "items": {"type": "string"}},
                "complex": {"type": "object"},
            },
            "required": ["name", "count"],
        }
        params, required = _simple_params(schema)
        self.assertEqual(required, ("name", "count"))
        self.assertEqual(params["name"]["type"], "string")
        self.assertEqual(params["count"]["type"], "integer")
        self.assertEqual(params["rating"]["type"], "number")
        self.assertEqual(params["active"]["type"], "boolean")
        self.assertEqual(params["category"]["enum"], ["A", "B"])
        self.assertEqual(params["tags"]["type"], "array")
        self.assertEqual(params["complex"]["type"], "any")

    def test_routing_connectors_fast_path(self):
        # When whatsapp is disabled, routing whatsapp sentence doesn't match
        self.assertFalse(self.engine.connectors.enabled("whatsapp"))
        route = self.engine.router.route("send a whatsapp to 919876543210 saying I am on my way")
        self.assertIsNone(route)

        # Enable whatsapp
        self.engine.connectors.set_enabled("whatsapp", True)
        route = self.engine.router.route("send a whatsapp to 919876543210 saying I am on my way")
        self.assertIsNotNone(route)
        self.assertEqual(route.tool, "whatsapp_message")
        self.assertEqual(route.args["phone"], "919876543210")
        self.assertEqual(route.args["text"], "I am on my way")

        # Test sheets routing
        self.assertFalse(self.engine.connectors.enabled("sheets"))
        route_sheet = self.engine.router.route("add a row to expenses with coffee and 120")
        self.assertIsNone(route_sheet)

        self.engine.connectors.set_enabled("sheets", True)
        route_sheet = self.engine.router.route("add a row to expenses with coffee and 120")
        self.assertIsNotNone(route_sheet)
        self.assertEqual(route_sheet.tool, "sheet_add_row")
        self.assertEqual(route_sheet.args["sheet"], "expenses")
        self.assertEqual(route_sheet.args["values"], ["coffee", "120"])

        route_read = self.engine.router.route("read my expenses sheet")
        self.assertIsNotNone(route_read)
        self.assertEqual(route_read.tool, "sheet_read")
        self.assertEqual(route_read.args["sheet"], "expenses")

    def test_top_apps_connectors(self):
        c = self.engine.connectors
        
        # Test spotify
        c.set_enabled("spotify", True)
        self.assertIn("spotify_play", self.engine.registry)
        route_spot = self.engine.router.route("play Bohemian Rhapsody on spotify")
        self.assertIsNotNone(route_spot)
        self.assertEqual(route_spot.tool, "play_music")          # ARES's own player handles plain "play"
        self.assertEqual(route_spot.args["query"], "Bohemian Rhapsody")

        # Test youtube
        c.set_enabled("youtube", True)
        self.assertIn("youtube_play", self.engine.registry)
        route_yt = self.engine.router.route("play lofi hip hop on youtube")
        self.assertIsNotNone(route_yt)
        self.assertEqual(route_yt.tool, "play_youtube")          # opens the first video, not the results page

        # Test github
        c.set_enabled("github", True)
        self.assertIn("github_repo", self.engine.registry)
        route_gh = self.engine.router.route("open torvalds/linux on github")
        self.assertIsNotNone(route_gh)
        self.assertEqual(route_gh.tool, "github_repo")
        self.assertEqual(route_gh.args["repo"], "torvalds/linux")

        # Test maps
        c.set_enabled("maps", True)
        self.assertIn("maps_directions", self.engine.registry)
        route_maps = self.engine.router.route("directions to Central Park on maps")
        self.assertIsNotNone(route_maps)
        self.assertEqual(route_maps.tool, "maps_directions")
        self.assertEqual(route_maps.args["destination"], "Central Park")

        # Test notes
        c.set_enabled("notion", True)
        self.assertIn("notes_add", self.engine.registry)
        route_note = self.engine.router.route("take a note: buy groceries tomorrow")
        self.assertIsNotNone(route_note)
        self.assertEqual(route_note.tool, "notes_add")
        self.assertEqual(route_note.args["text"], "buy groceries tomorrow")


class McpTest(EngineCase):
    """A real child process speaking the Model Context Protocol over stdio."""

    def setUp(self):
        super().setUp()
        import sys
        server = Path(__file__).parent / "fake_mcp_server.py"
        self.engine.connectors.add_mcp("demo", f'"{sys.executable}" "{server}"')

    def tearDown(self):
        self.engine.connectors.stop()
        super().tearDown()

    def test_added_connector_is_off_until_switched_on(self):
        status = {c["name"]: c for c in self.engine.connectors.status()}
        self.assertFalse(status["demo"]["enabled"])
        self.assertNotIn("demo_echo", self.engine.registry)

    def test_stop_reaps_mcp_process_and_closes_pipes(self):
        self.engine.connectors.trust("demo")
        self.engine.connectors.set_enabled("demo", True)
        server = self.engine.connectors._servers["demo"]
        process = server._process
        server.stop()
        self.assertIsNone(server._process)
        self.assertIsNotNone(process.poll())
        self.assertTrue(process.stdin.closed)
        self.assertTrue(process.stdout.closed)

    def test_tools_appear_and_every_call_is_confirmed(self):
        self.engine.connectors.trust("demo")
        self.engine.connectors.set_enabled("demo", True)
        status = {c["name"]: c for c in self.engine.connectors.status()}
        self.assertEqual(status["demo"]["error"], "")
        self.assertEqual({t["name"] for t in status["demo"]["tools"]}, {"demo_echo", "demo_wipe"})
        echo = self.engine.registry.get("demo_echo")
        # The server says echo is read-only; ARES does not take its word for it.
        self.assertEqual(echo.risk, Risk.REVERSIBLE)
        self.assertEqual(self.engine.registry.get("demo_wipe").risk, Risk.DESTRUCTIVE)

        from ares.router import Route
        r = self.engine._propose(Route("demo_echo", {"text": "hello", "extra": {"a": 1}}, source="llm"), "say hello", 1.0)
        self.assertEqual(r.kind, "confirm")
        r = self.say("yes")
        self.assertEqual((r.kind, r.text), ("done", "echo: hello"))

    def test_connector_error_is_reported_not_raised(self):
        self.engine.connectors.trust("demo")
        self.engine.connectors.set_enabled("demo", True)
        from ares.router import Route
        r = self.engine._propose(Route("demo_wipe", {}, source="llm"), "wipe it", 1.0)
        self.assertEqual(r.kind, "confirm")
        r = self.say("yes")
        self.assertEqual(r.kind, "error")
        self.assertIn("refused", r.text)

    def test_switching_off_removes_tools_and_stops_the_process(self):
        self.engine.connectors.trust("demo")
        self.engine.connectors.set_enabled("demo", True)
        server = self.engine.connectors._servers["demo"]
        self.engine.connectors.set_enabled("demo", False)
        self.assertNotIn("demo_echo", self.engine.registry)
        self.assertIsNone(server._process)

    def test_bad_command_shows_an_error(self):
        self.engine.connectors.add_mcp("broken", "this-program-does-not-exist-anywhere")
        self.engine.connectors.trust("broken")
        self.engine.connectors.set_enabled("broken", True)
        status = {c["name"]: c for c in self.engine.connectors.status()}
        self.assertTrue(status["broken"]["error"])
        self.assertEqual(status["broken"]["tools"], [])

    def test_model_schema_stays_valid_json_schema(self):
        from ares.brain import Brain
        self.engine.connectors.trust("demo")
        self.engine.connectors.set_enabled("demo", True)
        for c in self.engine.connectors.status():
            if c["kind"] == "built-in":
                self.engine.connectors.set_enabled(c["name"], True)
        brain = Brain(self.cfg, self.engine.registry, transport=lambda *a: {})
        props = brain._schema["properties"]["args"]["properties"]
        allowed = {"string", "integer", "number", "boolean", "array", "object"}
        for key, spec in props.items():
            self.assertIn(spec.get("type", "string"), allowed, key)
        self.assertIn("demo_echo", brain._schema["properties"]["tool"]["enum"])

