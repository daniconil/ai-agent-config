import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


CATALOG = {"models": [
    {"slug": "gpt-6.1-terra", "supported_reasoning_levels": [{"effort": "medium"}]},
    {"slug": "gpt-6.2-sol", "supported_reasoning_levels": [{"effort": "medium"}]},
    {"slug": "gpt-6.3-astra", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}]},
]}


class Integration(unittest.TestCase):
    def test_isolated_home(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            def sync(*args, expected=0):
                result = subprocess.run([ROOT / "sync.sh", "--tool", "codex", *args],
                                        env=dict(os.environ, HOME=directory), cwd=directory,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, expected, result.stderr)
                return result.stdout
            sync("--dry-run")
            sync("--apply", expected=1)
            self.assertFalse(list(home.iterdir()))
            (home / ".codex").mkdir()
            cache = home / ".codex/models_cache.json"
            cache.write_text(json.dumps({"models": CATALOG["models"][1:]}))
            sync("--apply", expected=1)
            cache.write_text(json.dumps(CATALOG))
            sync("--check", expected=2)
            sync("--apply")
            sync("--check")
            sync("--apply")
            sync("--rollback")
            sync("--check", expected=2)
            self.assertFalse((home / ".codex/agents").exists())

    def test_role_without_inference(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            env = dict(os.environ, HOME=directory, PATH=directory+":"+os.environ["PATH"])
            for key in ("CODEX_HOME", "OPENAI_BASE_URL", "OPENAI_API_KEY",
                        "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"):
                env.pop(key, None)
            (home / ".codex").mkdir()
            (home / ".codex/models_cache.json").write_text(json.dumps(CATALOG))
            binary = home / "codex"
            binary.write_text("""#!/bin/sh
case "$1" in
  --version) echo 'codex-cli 0.180.0' ;;
  login) echo 'Logged in using ChatGPT' ;;
  exec) cat > task ;;
  *) exit 1 ;;
esac
""")
            binary.chmod(0o700)
            subprocess.run(["git", "init", "-q"], env=env, cwd=home, check=True)
            subprocess.run([ROOT / "sync.sh", "--tool", "codex", "--apply"],
                           cwd=home, env=env, check=True, capture_output=True)
            for role in ("WRITE", "READ"):
                result = subprocess.run(["python3", "-B", ROOT / "ai/scripts/role.py", role, "--run"],
                                        cwd=home, env=env, input="example", capture_output=True, text=True)
                if role == "WRITE":
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse((home / "task").exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("example", (home / "task").read_text())
