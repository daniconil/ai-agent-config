import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from configuration import ROOT, load
from read_lab import check_codex_sandbox, codex, correct_answer, native_profile, prepare

FINDING = {"archivo": "shipping.py", "linea": 3, "subtotal": 5000,
           "esperado": 0, "actual": 395}


class ReviewLab(unittest.TestCase):
    def setUp(self):
        self.config = load(ROOT / "orchestration.json")

    def test_only_review(self):
        files = native_profile(self.config, "REVIEW")
        self.assertNotIn("agents/read.md", files)
        text = files["agents/review.md"]
        self.assertIn("model: openai-codex/gpt-6.3-astra", text)
        self.assertIn("thinking: medium", text)
        self.assertIn("tools: read\n", text)
        self.assertIn("inheritProjectContext: false", text)
        self.assertIn("allowNestedSubagents: false", text)
        self.assertIn((ROOT / "prompts/review.md").read_text().strip(), text)
        with tempfile.TemporaryDirectory() as tmp:
            project = prepare(Path(tmp), self.config, "REVIEW")
            self.assertEqual(list(project.iterdir()), [project / "change.diff"])

    def test_reject_false_positives_and_inaccurate_reports(self):
        self.assertTrue(correct_answer("REVIEW", json.dumps([FINDING])))
        for bad in ([], [FINDING, FINDING], [dict(FINDING, linea=2)],
                    [dict(FINDING, esperado=False)], [dict(FINDING, actual=0)],
                    [dict(FINDING, subtotal=5001)]):
            self.assertFalse(correct_answer("REVIEW", json.dumps(bad)))
        self.assertFalse(correct_answer("REVIEW", "sin hallazgos"))

    @patch("read_lab.subprocess.run")
    def test_cli_receives_no_solution(self, run):
        def simulate(args, **opts):
            cwd = Path(opts["cwd"])
            if args[0] == "git":
                (cwd / ".git").mkdir()
            else:
                self.assertEqual(args[-2:], ["REVIEW", "--run"])
                self.assertNotIn("linea 3", opts["input"])
                self.assertNotIn("subtotal >", opts["input"])
                self.assertNotIn(json.dumps([FINDING]), opts["input"])
                self.assertEqual(set(p.name for p in cwd.iterdir()), {".git", "change.diff"})
            log = "model: gpt-6.3-astra\nreasoning effort: medium\nsandbox: read-only"
            return subprocess.CompletedProcess(args, 0, json.dumps([FINDING]), log)
        run.side_effect = simulate
        self.assertTrue(codex(self.config, "REVIEW")["correct"])
        self.assertEqual(run.call_count, 2)

    @patch("read_lab.subprocess.run")
    def test_fail_closed_on_writable_sandbox(self, run):
        def writable(args, **opts):
            (Path(opts["cwd"]) / "forbidden").touch()
            return subprocess.CompletedProcess(args, 0)
        run.side_effect = writable
        with self.assertRaises(ValueError):
            check_codex_sandbox()
