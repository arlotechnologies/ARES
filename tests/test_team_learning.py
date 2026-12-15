import json

from ares import learning, team

from .helpers import EngineCase


class FakeBrain:
    def __init__(self, cfg):
        self.cfg, self.calls = cfg, []

    def available(self):
        return True

    def ask_json(self, system, user, schema):
        self.calls.append(system.split(".")[0])
        if "parts" in schema["properties"]:
            return {"parts": ["battery life", "price", "weight"]}
        return {"answer": "Pick the lighter one." if "judge" in system else "noted"}


class TeamTest(EngineCase):
    def test_team_plans_works_critiques_and_judges(self):
        brain = FakeBrain(self.cfg)
        answer = team.run(brain, "Which laptop should I buy?")
        self.assertEqual(answer, "Pick the lighter one.")
        self.assertEqual(brain.calls.count("You are an expert on the team"), 2)    # local model: two workers
        self.assertIn("You are the critic", brain.calls)

    def test_team_is_a_read_only_tool(self):
        self.engine.brain = FakeBrain(self.cfg)
        r = self.engine.registry.get("ask_team").run({"question": "x"}, self.engine.ctx)
        self.assertTrue(r.ok)


class LearningTest(EngineCase):
    def test_export_keeps_personal_rules_on_the_laptop(self):
        self.store.learn("make it quieter", "set_volume", {"delta": -20})
        self.store.learn("message mum hello", "create_file", {"text": "hello mum"})      # free text: personal
        self.store.learn("call 9876543210", "set_volume", {"delta": 10})                # digits: personal
        path, count = learning.export_pack(self.store, self.engine.registry)
        pack = json.loads(open(path, encoding="utf-8").read())
        self.assertEqual(count, 1)
        self.assertEqual(pack["rules"][0]["phrase"], "make it quieter")

    def test_import_skips_risky_unknown_and_existing_rules(self):
        self.store.learn("too loud", "set_volume", {"delta": -10})
        pack = {"ares_pack": 1, "rules": [
            {"phrase": "too loud", "tool": "set_volume", "args": {"delta": -50}},          # never overrides yours
            {"phrase": "bin everything", "tool": "delete_files", "args": {"folder": "x"}},  # risky: skipped
            {"phrase": "launch rockets", "tool": "no_such_tool", "args": {}},
            {"phrase": "Lights Down", "tool": "set_brightness", "args": {"delta": -30}}]}
        added = learning.import_pack(self.store, self.engine.registry, json.dumps(pack))
        self.assertEqual(added, 1)
        self.assertEqual(self.store.learned("lights down")[0], "set_brightness")
        self.assertEqual(self.store.learned("too loud")[1], {"delta": -10})
