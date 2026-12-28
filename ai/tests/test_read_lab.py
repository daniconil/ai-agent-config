import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from configuration import ROOT, load
from read_lab import codex, native, native_profile


class ReadLab(unittest.TestCase):
    def setUp(self):
        self.config = load(ROOT / "orchestration.json")

    def test_scoped_profile(self):
        files = native_profile(self.config)
        settings = json.loads(files["settings.json"])
        self.assertEqual(settings["subagents"]["modelScope"], {
            "strict": True, "enforce": True, "allow": ["openai-codex/gpt-6.1-terra"]})
        self.assertFalse(settings["retry"]["enabled"])
        self.assertIn("\ntools: read\n", files["agents/read.md"])
        self.assertIn("\nallowNestedSubagents: false\n", files["agents/read.md"])
        self.assertEqual([f for f in files if f.startswith("agents/")], ["agents/read.md"])

    def test_model_change_stops_experiment(self):
        self.config["roles"]["READ"]["model"] = "gpt-6.2-sol"
        with self.assertRaises(ValueError):
            native_profile(self.config)

    @patch("read_lab.sandbox", return_value=["bwrap", "--unshare-all", "node"])
    @patch("read_lab.run")
    def test_offline_no_auth_or_network(self, run, box):
        run.return_value = dict(model="openai-codex/gpt-6.1-terra", effort="medium",
                                tools=["read"], correct=True)
        with tempfile.TemporaryDirectory() as home:
            native(Path(home), self.config)
            cmd = " ".join(map(str, run.call_args.args[0]))
            for denied in ("auth.json", "--share-net", "--live"):
                self.assertNotIn(denied, cmd)
            self.assertFalse(box.call_args.args[1].exists())
            run.return_value["tools"].append("write")
            with self.assertRaises(ValueError):
                native(Path(home), self.config)

    @patch("read_lab.sandbox", return_value=["bwrap", "--unshare-all", "node"])
    @patch("read_lab.run")
    @patch("read_lab.subprocess.run", return_value=subprocess.CompletedProcess([], 1, "not_ready"))
    def test_no_route_on_missing_login(self, status, run, box):
        with tempfile.TemporaryDirectory() as home, self.assertRaises(ValueError):
            native(Path(home), self.config, live=True)
        run.assert_not_called()
        status.assert_called_once()

    @patch("read_lab.subprocess.run")
    def test_cli_once_with_fixture(self, run):
        log = "model: gpt-6.1-terra\nreasoning effort: medium\nsandbox: read-only\ntokens used\n3,639"
        def simulate(args, **opts):
            if args[0] == "git":
                (Path(opts["cwd"]) / ".git").mkdir()
            else:
                self.assertEqual(args[-2:], ["READ", "--run"])
            return subprocess.CompletedProcess(args, 0, "17@sample.py:3", log)
        run.side_effect = simulate
        self.assertEqual(codex(self.config)["tokens"], 3639)
        self.assertEqual(run.call_count, 2)

    @patch("read_lab.run")
    @patch("read_lab.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "ready"))
    def test_oauth_mount_after_lab(self, status, run):
        run.return_value = dict(model="openai-codex/gpt-6.1-terra", effort="medium",
                                tools=["read"], answer="17@sample.py:3", tokens=42)
        with tempfile.TemporaryDirectory() as home:
            box = ["bwrap", "--unshare-all", "--bind", "temporary", "/lab", "node"]
            with patch("read_lab.sandbox", return_value=box):
                native(Path(home), self.config, live=True)
            cmd = run.call_args.args[0]
            idx = cmd.index("/lab/home/.pi/agent/auth.json")
            self.assertGreater(idx, cmd.index("/lab"))
            self.assertEqual(cmd[idx-2], "--ro-bind")
            self.assertLess(idx, cmd.index("node"))
