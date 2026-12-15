from ares import providers
from ares.builtin_connectors import github, telegram
from ares.registry import ToolError

from .helpers import EngineCase


class AccountsTest(EngineCase):
    def setUp(self):
        super().setUp()
        self.vault = {}
        self._saved = (providers.store_secret, providers.read_secret, providers.delete_secret)
        providers.store_secret = lambda t, v: self.vault.__setitem__(t, v)
        providers.read_secret = lambda t: self.vault.get(t)
        providers.delete_secret = lambda t: self.vault.pop(t, None)
        self.calls = []
        self._github_call, self._telegram_call = github.call, telegram.call

    def tearDown(self):
        providers.store_secret, providers.read_secret, providers.delete_secret = self._saved
        github.call, telegram.call = self._github_call, self._telegram_call
        super().tearDown()

    def fake(self, routes):
        def call(method, url, token="", body=None, headers=None, service="", auth="Bearer"):
            self.calls.append((method, url, token, body))
            for key, value in routes.items():
                if key in url:
                    return value
            raise ToolError("unexpected " + url)
        return call

    def test_github_connect_store_token_and_read_notifications(self):
        github.call = self.fake({"/user/repos": [{"full_name": "me/ares", "private": True}],
                                 "/user": {"login": "octocat"},
                                 "/notifications": [{"repository": {"full_name": "me/ares"}, "subject": {"title": "Fix login"}}]})
        c = self.engine.connectors
        c.set_enabled("github", True)
        message = c.configure("github", {"token": "github_pat_secret123"})
        self.assertEqual(message, "Connected as @octocat")
        self.assertEqual(self.vault["ARES:conn:github:token"], "github_pat_secret123")
        self.assertNotIn("github_pat_secret123", str(self.cfg.data))          # never in the config file
        status = {s["name"]: s for s in c.status()}["github"]
        self.assertTrue(status["fields"][0]["set"])
        self.assertEqual(status["fields"][0]["value"], "")                    # secrets are never sent to the page
        self.assertTrue(status["account"]["ok"])
        tool = self.engine.registry.get("github_notifications")
        result = tool.run({}, self.engine.ctx)
        self.assertIn("1 unread GitHub notification", result.message)
        self.assertEqual(self.calls[-1][2], "github_pat_secret123")

    def test_actions_without_an_account_say_how_to_connect(self):
        self.engine.connectors.set_enabled("github", True)
        with self.assertRaises(ToolError) as caught:
            self.engine.registry.get("github_my_repos").run({}, self.engine.ctx)
        self.assertIn("Connect your account first", str(caught.exception))

    def test_creating_an_issue_needs_an_explicit_yes(self):
        github.call = self.fake({"/issues": {"number": 7, "html_url": "x"}})
        self.vault["ARES:conn:github:token"] = "t"
        self.engine.connectors.set_enabled("github", True)
        from ares.router import Route
        r = self.engine._propose(Route("github_issue_create", {"repo": "me/ares", "title": "Bug"}, source="llm"), "file a bug", 1.0)
        self.assertEqual(r.kind, "confirm")
        self.assertEqual(self.say("ok").kind, "confirm")                       # "ok" is not enough
        self.assertEqual(self.say("yes").text, "Opened issue #7 in me/ares.")

    def test_bad_token_is_reported_and_remembered(self):
        def refuse(*a, **k):
            raise ToolError("GitHub did not accept the token.")
        github.call = refuse
        with self.assertRaises(ValueError):
            self.engine.connectors.configure("github", {"token": "wrong-token"})
        status = {s["name"]: s for s in self.engine.connectors.status()}["github"]
        self.assertFalse(status["account"]["ok"])

    def test_telegram_finds_the_chat_from_the_first_message(self):
        telegram.call = self.fake({"getMe": {"result": {"username": "ares_bot"}},
                                   "getUpdates": {"result": [{"message": {"chat": {"id": 42, "first_name": "Sam"}}}]},
                                   "sendMessage": {"ok": True}})
        message = self.engine.connectors.configure("telegram", {"bot_token": "123456789:" + "A" * 35})
        self.assertIn("messages go to Sam", message)
        self.assertEqual(self.cfg["connectors"]["settings"]["telegram"]["chat_id"], "42")

    def test_disconnect_forgets_secrets(self):
        self.vault["ARES:conn:github:token"] = "t"
        self.engine.connectors.disconnect("github")
        self.assertNotIn("ARES:conn:github:token", self.vault)

    def test_email_send_checks_the_address(self):
        self.engine.connectors.set_enabled("gmail", True)
        self.vault["ARES:conn:gmail:app_password"] = "abcd"
        with self.assertRaises(ToolError):
            self.engine.registry.get("email_send").run({"to": "not-an-address", "body": "hi"}, self.engine.ctx)


class RegistryAppTest(AccountsTest):
    ENTRY = {"id": "io.example/slack", "title": "Slack", "description": "Slack workspace", "repository": "https://github.com/x/y",
             "command": ["npx", "-y", "slack-mcp@1.0.0"],
             "env": [{"name": "SLACK_BOT_TOKEN", "secret": True, "required": True, "help": "xoxb token"}]}

    def test_added_app_is_off_and_asks_for_its_settings(self):
        name = self.engine.connectors.add_from_registry(self.ENTRY)
        status = {s["name"]: s for s in self.engine.connectors.status()}[name]
        self.assertFalse(status["enabled"])
        self.assertEqual(status["kind"], "mcp")
        self.assertEqual(status["fields"][0]["name"], "SLACK_BOT_TOKEN")
        self.assertTrue(status["fields"][0]["secret"])
        self.engine.connectors.configure(name, {"SLACK_BOT_TOKEN": "xoxb-123"})
        self.assertEqual(self.vault[f"ARES:conn:{name}:SLACK_BOT_TOKEN"], "xoxb-123")

    def test_required_setting_missing_blocks_start(self):
        name = self.engine.connectors.add_from_registry(self.ENTRY)
        self.engine.connectors.trust(name)
        self.engine.connectors.set_enabled(name, True)
        status = {s["name"]: s for s in self.engine.connectors.status()}[name]
        self.assertIn("SLACK_BOT_TOKEN", status["error"])

    def test_only_package_runners_are_accepted(self):
        with self.assertRaises(ValueError):
            self.engine.connectors.add_from_registry({**self.ENTRY, "command": ["powershell", "-c", "anything"]})

    def test_names_never_clash(self):
        a = self.engine.connectors.add_from_registry(self.ENTRY)
        b = self.engine.connectors.add_from_registry(self.ENTRY)
        self.assertNotEqual(a, b)
