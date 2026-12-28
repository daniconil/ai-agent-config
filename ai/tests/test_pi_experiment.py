import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from configuration import ROOT, load, registered, validate
from pi_experiment import ACTIVE, TOOLS, compare, profile, start


class IsolatedPi(unittest.TestCase):
    def setUp(self):
        self.config = load(ROOT / "orchestration.json")

    def test_isolation_policy(self):
        for key, value in (("mode", "global"), ("settings.disableBuiltins", False),
                           ("config.maxSubagentDepth", 2), ("config.maxSubagentSpawnsPerSession", 0),
                           ("config.maxSubagentSpawnsPerSession", 1),
                           ("config.defaultSubagentContext", "fork"),
                           ("config.parallel.concurrency", 3)):
            with self.subTest(key=key):
                config = copy.deepcopy(self.config)
                section = config["piSubagents"]
                *path, name = key.split(".")
                for part in path:
                    section = section[part]
                section[name] = value
                with self.assertRaises(ValueError):
                    validate(config)

    def test_profile(self):
        control = profile(self.config, False)
        trial = profile(self.config, True)
        self.assertNotIn("subagents", control["agent/settings.json"])
        self.assertTrue(trial["agent/settings.json"]["subagents"]["disableBuiltins"])
        self.assertNotIn("packages", trial["agent/settings.json"])
        self.assertEqual(control["agent/autorouter.json"], trial["agent/autorouter.json"])

    def test_registered_package_formats(self):
        for entry in ("npm:pi-subagents", {"source": "npm:pi-subagents@0.87.0"}):
            self.assertTrue(registered({"packages": [entry]}, "pi-subagents"))
        self.assertFalse(registered({"packages": ["npm:pi-subagents-other"]}, "pi-subagents"))

    def test_collision_detection(self):
        before = dict(selected="autorouter/tiered", models=["autorouter/tiered", "fallback/simple"],
                      commands=["autorouter"], active=["read"], tools=["read"])
        after = dict(before, active=["read", *ACTIVE], tools=["read", *TOOLS])
        compare(before, after)
        for key, bad in (("selected", "other"), ("tools", list(TOOLS)),
                         ("commands", ["autorouter", "run"]), ("active", ["read"])):
            with self.assertRaises(ValueError):
                compare(before, dict(after, **{key: bad}))
        with self.assertRaises(ValueError):
            compare(dict(before, tools=["read", "subagent"]), after)

    def test_cleanup_on_sandbox_failure(self):
        with tempfile.TemporaryDirectory() as home:
            with patch("pi_experiment.sandbox", side_effect=OSError) as sandbox:
                with self.assertRaises(OSError):
                    start(Path(home), self.config, True)
            self.assertFalse(sandbox.call_args.args[1].exists())
            self.assertFalse(list(Path(home).iterdir()))
