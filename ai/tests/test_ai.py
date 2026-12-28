from pathlib import Path
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from configuration import ROOT, load, render, validate
from role import command
from storage import Store, write


class Policies(unittest.TestCase):
    def setUp(self):
        self.config = load(ROOT / "orchestration.json")

    def test_permissions(self):
        for key, bad in (("delegates", ["WRITE"]), ("sandbox", "workspace-write"),
                         ("model", "unknown"), ("effort", "unlimited"), ("prompt", "../other.md")):
            config = load(ROOT / "orchestration.json")
            config["roles"]["READ"][key] = bad
            with self.assertRaises(ValueError):
                validate(config)

    def test_routes(self):
        for key, bad in (("provider", "copilot"), ("fallback", ["openai"]),
                         ("model", "unknown"), ("token", "private")):
            config = load(ROOT / "orchestration.json")
            config["execution"][key] = bad
            with self.assertRaises(ValueError):
                validate(config)

    def test_commands(self):
        self.assertEqual(render(self.config), render(self.config))
        files = render(self.config)
        for role, expected in {
            "READ": ("gpt-6.1-terra", "medium"),
            "WRITE": ("gpt-6.2-sol", "medium"),
            "REFACTOR": ("gpt-6.3-astra", "medium"),
            "REVIEW": ("gpt-6.3-astra", "medium"),
        }.items():
            cmd = command(self.config, role)
            self.assertIn("--no-subagents", cmd)
            self.assertEqual((cmd[cmd.index("--model")+1], cmd[cmd.index("--effort")+1]), expected)
            profile = tomllib.loads(files[role.lower()+".toml"].decode())
            self.assertEqual((profile["model"], profile["model_reasoning_effort"]), expected)
            self.assertIn("read-only" if role in ("READ", "REVIEW") else "workspace-write", cmd)


class Installation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.files = render(load(ROOT / "orchestration.json"))

    def store(self):
        return Store(self.home, self.files)

    def test_clean_install_and_restore(self):
        self.store().apply()
        current = self.store()
        self.assertFalse(current.changed)
        current.apply()
        self.assertEqual(len(list(current.state.glob("backup-*"))), 1)
        self.files["read.toml"] += b"\n"
        self.store().apply()
        self.store().rollback()
        self.assertEqual(self.store().changed, ["read.toml"])
        self.store().rollback()
        self.assertFalse(list(current.base.iterdir()))

    def test_preserve_local(self):
        self.store().apply()
        path = self.store().base / "read.toml"
        path.write_text("custom")
        with self.assertRaises(ValueError):
            self.store().apply()
        with self.assertRaises(ValueError):
            self.store().rollback()
        self.assertEqual(path.read_text(), "custom")

    def test_links(self):
        current = self.store()
        current.prepare()
        (current.base / "read.toml").symlink_to(self.home / "missing")
        with self.assertRaises(ValueError):
            self.store()

    def test_failure(self):
        def fail(path, data):
            if path.name == "write.toml":
                raise OSError()
            write(path, data)
        with patch("storage.write", side_effect=fail), self.assertRaises(OSError):
            self.store().apply()
        self.assertFalse(list(self.store().base.iterdir()))
