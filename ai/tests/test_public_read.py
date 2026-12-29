import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from configuration import ROOT, load, validate
from public_read import prepare, classify
from role import command


class PublicRead(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "project"
        self.root.mkdir()
        self.file = self.root / "sample.py"
        self.file.write_text("x = 1")
        self.allow = self.home / ".config/config-sync/public-projects.json"
        self.allow.parent.mkdir(parents=True)
        self.allow.write_text(json.dumps([str(self.root)]))
        self.allow.chmod(0o600)
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()
        git("init", "-q")
        git("add", "sample.py")
        git("update-ref", "refs/remotes/origin/HEAD", git("write-tree"))
        self.config = load(ROOT / "orchestration.json")

    def plan(self, filename="sample.py", task="overview"):
        return prepare(self.home, self.root, filename, task, self.config["projectPolicy"])

    def test_routes(self):
        self.assertIn("gpt-6.1-terra", command(self.config, "READ"))
        self.assertTrue(self.plan()["model"].startswith("nvidia/"))
        self.file.write_text("private change")
        with self.assertRaises(ValueError):
            self.plan()

    def test_private(self):
        self.allow.write_text("[]")
        with self.assertRaises(ValueError):
            self.plan()

    def test_deny_wins(self):
        (self.home / ".pi").mkdir()
        (self.home / ".pi/no-cloud").touch()
        with self.assertRaises(ValueError):
            self.plan()

    def test_automatic(self):
        policy = self.config["projectPolicy"]
        def route():
            return prepare(self.home, self.root, "sample.py", "overview", policy, auto=True)
        self.assertIn("nvidia/", route()["model"])
        (self.root / ".pi").mkdir()
        (self.root / ".pi/sensitive").touch()
        self.assertEqual(classify(self.home, self.root, policy), "sensitive")
        self.assertNotIn("model", route())
        (self.root / ".pi/sensitive").unlink()
        self.allow.unlink()
        self.assertEqual(classify(self.home, self.root, policy), "private")
        self.assertNotIn("model", route())
        (self.root / ".pi/no-cloud").touch()
        with self.assertRaises(ValueError):
            route()

    def test_unpublished_and_sensitive(self):
        for name in ("local.py", "credentials.py", "secrets.md"):
            (self.root / name).write_text("private")
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                self.plan(name)
        self.file.write_text("token = 'abcdefghijklmnop'")
        with self.assertRaises(ValueError):
            self.plan()

    def test_scope(self):
        (self.root / "link.py").symlink_to(self.file)
        for name in ("link.py", "../sample.py", ".env", str(self.file)):
            with self.assertRaises(ValueError):
                self.plan(name)
        with self.assertRaises(ValueError):
            self.plan(task="diagnose")
        self.allow.chmod(0o644)
        with self.assertRaises(ValueError):
            self.plan()

    def test_fallback(self):
        self.config["projectPolicy"]["publicRead"]["fallback"] = ["openai"]
        with self.assertRaises(ValueError):
            validate(self.config)
