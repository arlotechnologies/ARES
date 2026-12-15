import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ares import providers
from ares.brain import Brain

from .helpers import EngineCase


class FakeOpenAI(BaseHTTPRequestHandler):
    """A local OpenAI-compatible server, like LM Studio."""
    calls: list = []
    reject_schema = False

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps({"data": [{"id": "gemma-3-4b"}, {"id": "qwen3-8b"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOpenAI.calls.append(payload)
        if FakeOpenAI.reject_schema and payload["response_format"]["type"] == "json_schema":
            self.send_response(400); self.end_headers(); return
        content = json.dumps({"tool": "set_volume", "args": {"delta": -20}})
        body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


class LocalAppTest(EngineCase):
    def setUp(self):
        super().setUp()
        FakeOpenAI.calls, FakeOpenAI.reject_schema = [], False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.cfg["llm"].update(enabled=True, provider="lmstudio", model="gemma-3-4b",
                               base_url=f"http://127.0.0.1:{self.server.server_port}/v1")
        self.engine.brain = Brain(self.cfg, self.engine.registry)

    def tearDown(self):
        self.server.shutdown(); self.server.server_close()
        super().tearDown()

    def test_local_app_answers_through_the_safety_layer(self):
        self.assertTrue(self.engine.brain.available())
        r = self.say("my ears are ringing from all this")
        self.assertEqual((r.kind, r.tool), ("confirm", "set_volume"))
        sent = FakeOpenAI.calls[0]
        self.assertEqual(sent["model"], "gemma-3-4b")
        self.assertEqual(sent["messages"][0]["role"], "system")
        self.assertEqual(sent["response_format"]["type"], "json_schema")
        self.say("no")

    def test_falls_back_to_json_mode_when_schema_is_refused(self):
        FakeOpenAI.reject_schema = True
        r = self.say("my ears are ringing from all this")
        self.assertEqual(r.tool, "set_volume")
        self.assertEqual(FakeOpenAI.calls[-1]["response_format"], {"type": "json_object"})
        self.say("no")

    def test_server_gone_gives_a_clear_message(self):
        self.server.shutdown(); self.server.server_close()
        self.engine.brain._local_seen = (9e18, True)    # pretend it was up a moment ago
        r = self.say("my ears are ringing from all this")
        self.assertEqual(r.kind, "error")
        self.assertIn("Could not reach the model server", r.text)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)   # tearDown shuts this one down
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def test_local_base_must_be_on_this_computer(self):
        self.cfg["llm"]["base_url"] = "http://example.com/v1"
        with self.assertRaises(providers.ProviderError):
            providers.complete(self.cfg, "s", [{"role": "user", "content": "hi"}], {})


class CloudTest(EngineCase):
    def test_missing_key_is_reported(self):
        self.cfg["llm"].update(enabled=True, provider="openai", model="some-model")
        original = providers.load_key
        providers.load_key = lambda p: None
        try:
            self.engine.brain = Brain(self.cfg, self.engine.registry)
            self.assertFalse(self.engine.brain.available())
            with self.assertRaises(providers.ProviderError):
                providers.complete(self.cfg, "s", [], {})
        finally:
            providers.load_key = original

    def test_anthropic_schema_is_made_strict(self):
        strict = providers._strict_schema({"type": "object", "properties": {
            "args": {"type": "object", "properties": {"x": {"type": "string"}}}}})
        self.assertFalse(strict["additionalProperties"])
        self.assertFalse(strict["properties"]["args"]["additionalProperties"])

    def test_key_round_trip_in_credential_manager(self):
        original = providers._target
        providers._target = lambda p: f"ARES-TEST-ONLY:{p}"      # never touch the user's real keys
        try:
            providers.save_key("groq", "gsk_test_1234567890abcd")
            self.assertEqual(providers.load_key("groq"), "gsk_test_1234567890abcd")
            self.assertEqual(providers.key_hint("groq"), "…abcd")
            providers.forget_key("groq")
            self.assertIsNone(providers.load_key("groq"))
            with self.assertRaises(providers.ProviderError):
                providers.save_key("groq", "has space")
        finally:
            providers._target = original


if __name__ == "__main__":
    unittest.main()


class ParallelEnginesTest(EngineCase):
    def setUp(self):
        super().setUp()
        import time
        self.cfg["llm"].update(enabled=True, provider="ollama", model="qwen3:4b", use_online=True,
                               online={"provider": "groq", "model": "fast-model"})
        self.brain = Brain(self.cfg, self.engine.registry)
        self.brain._local_seen = (9e18, True)
        self._load = providers.load_key
        providers.load_key = lambda p: "test-key"
        self.time = time

    def tearDown(self):
        providers.load_key = self._load
        super().tearDown()

    def test_first_valid_answer_wins(self):
        def slow_local(payload):
            self.time.sleep(0.6)
            return json.dumps({"tool": "clock", "args": {}})
        self.brain._local = slow_local
        self.brain._online = lambda payload: json.dumps({"tool": "set_volume", "args": {"delta": -20}})
        tool, args, _ = self.brain.choose("too loud")
        self.assertEqual((tool, self.brain.last_engine), ("set_volume", "online"))

    def test_online_is_off_unless_switched_on(self):
        self.cfg["llm"]["use_online"] = False
        calls = []
        self.brain._local = lambda payload: calls.append("local") or json.dumps({"tool": "clock", "args": {}})
        self.brain._online = lambda payload: calls.append("online") or json.dumps({"tool": "clock", "args": {}})
        self.brain.choose("what is the time")
        self.assertEqual(calls, ["local"])

    def test_a_failing_engine_does_not_block_the_other(self):
        def broken(payload):
            raise providers.ProviderError("no credit")
        self.brain._online = broken
        self.brain._local = lambda payload: json.dumps({"tool": "clock", "args": {}})
        tool, _, _ = self.brain.choose("time please")
        self.assertEqual(tool, "clock")
