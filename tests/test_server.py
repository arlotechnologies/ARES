import json
import threading
import urllib.error
import urllib.request

from ares.ui.server import Bus, make_server

from .helpers import EngineCase


class ServerTest(EngineCase):
    def setUp(self):
        super().setUp()
        self.bus = Bus()
        self.server, self.token = make_server(self.engine, self.bus, 0)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def call(self, path, body=None, token=None, host=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-ARES-Token"] = token
        if host:
            headers["Host"] = host
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as reply:
                return reply.status, json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_listens_on_loopback_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_commands_need_the_token(self):
        code, _ = self.call("/api/command", {"text": "what time is it"})
        self.assertEqual(code, 403)
        code, _ = self.call("/api/command", {"text": "what time is it"}, token="wrong")
        self.assertEqual(code, 403)
        code, reply = self.call("/api/command", {"text": "what time is it"}, token=self.token)
        self.assertEqual((code, reply["kind"], reply["tool"]), (200, "done", "clock"))

    def test_other_host_names_are_refused(self):
        code, _ = self.call("/api/state", token=self.token, host="evil.example.com")
        self.assertEqual(code, 403)

    def test_foreign_origin_is_refused_even_with_token(self):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/command", data=b'{"text":"what time is it"}',
            headers={"Content-Type": "application/json", "X-ARES-Token": self.token,
                     "Origin": "https://evil.example"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 403)

    def test_malformed_body_is_rejected(self):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/command", data=b"[]",
            headers={"Content-Type": "application/json", "X-ARES-Token": self.token})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 400)

    def test_page_carries_the_token_and_state_reads(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=5) as reply:
            page = reply.read().decode("utf-8")
        self.assertIn(self.token, page)
        self.assertNotIn("__ARES_TOKEN__", page)
        code, state = self.call("/api/state", token=self.token)
        self.assertEqual(code, 200)
        self.assertEqual(len(state["permissions"]), 7)

    def test_permission_switch_and_bad_folder(self):
        code, state = self.call("/api/permission", {"name": "files", "value": False}, token=self.token)
        self.assertFalse(state["permissions"]["files"])
        code, _ = self.call("/api/permission", {"name": "root_access", "value": True}, token=self.token)
        self.assertEqual(code, 400)
        code, reply = self.call("/api/folders", {"roots": ["C:\\"]}, token=self.token)
        self.assertEqual(code, 400)
        self.assertIn("drive", reply["error"])

    def test_confirm_flow_over_http(self):
        target = self.make("a.txt")
        self.desk.selection = [str(target)]
        _, reply = self.call("/api/command", {"text": "delete this file"}, token=self.token)
        self.assertEqual(reply["kind"], "confirm")
        _, state = self.call("/api/state", token=self.token)
        self.assertEqual(state["pending"]["tool"], "delete_files")
        _, reply = self.call("/api/stop", {}, token=self.token)
        self.assertEqual(reply["kind"], "cancelled")
        self.assertTrue(target.exists())

    def test_assets_are_served_but_cannot_escape(self):
        import urllib.error
        import urllib.request
        from ares.ui.server import STATIC
        files = sorted((STATIC / "assets").glob("*.js"))
        if files:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/assets/{files[0].name}", timeout=5) as reply:
                self.assertEqual(reply.status, 200)
                self.assertIn("javascript", reply.headers["Content-Type"])
        for bad in ("/assets/../index.html", "/assets/..%2f..%2fcore.py", "/assets/%2e%2e/%2e%2e/core.py"):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}{bad}", timeout=5)
            self.assertIn(caught.exception.code, (403, 404), bad)

    def test_system_info_and_model_name_check(self):
        code, info = self.call("/api/system", token=self.token)
        self.assertEqual(code, 200)
        self.assertGreater(info["hardware"]["cores"], 0)
        self.assertIn(info["recommended"]["model"], [tier["model"] for tier in info["tiers"]])
        code, _ = self.call("/api/system")
        self.assertEqual(code, 403)
        for bad in ("", "a b", "x;calc", "m\"q"):
            code, _ = self.call("/api/model/pull", {"model": bad}, token=self.token)
            self.assertEqual(code, 400, bad)

    def test_connectors_api(self):
        code, items = self.call("/api/connectors", token=self.token)
        self.assertEqual(code, 200)
        self.assertTrue(any(item["name"] == "sheets" for item in items))

        # Enable sheets
        code, items = self.call("/api/connectors/enable", {"name": "sheets", "value": True}, token=self.token)
        self.assertEqual(code, 200)
        sheets = next(item for item in items if item["name"] == "sheets")
        self.assertTrue(sheets["enabled"])

        # Add MCP connector
        code, items = self.call("/api/connectors/mcp/add", {"name": "mytestmcp", "command": "python -m dummy"}, token=self.token)
        self.assertEqual(code, 200)
        self.assertTrue(any(item["name"] == "mytestmcp" for item in items))

        # Remove MCP connector
        code, items = self.call("/api/connectors/mcp/remove", {"name": "mytestmcp"}, token=self.token)
        self.assertEqual(code, 200)
        self.assertFalse(any(item["name"] == "mytestmcp" for item in items))

