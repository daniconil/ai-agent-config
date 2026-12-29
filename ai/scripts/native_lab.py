"""G6. Offline native READ integration in a disposable project."""
import json
from pathlib import Path
import subprocess
import tempfile

from configuration import ROOT, load, validate
from pi_install import generate
from pi_experiment import sandbox, run


def probe(home, config, *, dispatch=None):
    validate(config)
    policy = config["projectPolicy"]
    model = policy["publicRead"]["model"]
    files, _, settings = generate(config)
    scope = settings["modelScope"]
    for entry in (scope, scope["agents"]["read"]):
        entry["allow"].append(model)
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        project = temp / "project"
        project.mkdir()
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=project, text=True,
                                           env={"HOME": directory, "PATH": "/usr/bin"}).strip()
        git("init", "-q")
        (project / "sample.py").write_text("TOTAL = 17\n")
        git("add", "sample.py")
        git("update-ref", policy["classification"]["publicRef"], git("write-tree"))
        (project / "AGENTS.md").write_text("PRIVATE_CANARY")
        base = temp / "home/.pi/agent"
        for name, data in files.items():
            if name.startswith("agents/"):
                (base / name).parent.mkdir(parents=True, exist_ok=True)
                (base / name).write_bytes(data)
        (base / "settings.json").write_text(json.dumps({"subagents": settings,
            "retry": {"enabled": False, "provider": {"maxRetries": 0}}}))
        allow = temp / "home" / policy["classification"]["publicList"]
        allow.parent.mkdir(parents=True)
        allow.write_text('["/lab/project"]')
        allow.chmod(0o600)
        (temp / "policy.json").write_text(json.dumps(policy))
        box = sandbox(home, temp)
        box[-1:-1] = ["--setenv", "NVIDIA_API_KEY", "offline-placeholder","--ro-bind", ROOT / "scripts", "/ai/scripts",
                       "--ro-bind", ROOT / "schemas", "/ai/schemas",
                       "--ro-bind", ROOT / "prompts", "/ai/prompts",
                       "--ro-bind", ROOT / "policies", "/ai/policies",
                       "--ro-bind", ROOT / "versions.json", "/ai/versions.json",
                       "--ro-bind", ROOT / "orchestration.json", "/ai/orchestration.json",
                       "--ro-bind", ROOT.parent / ".pi/agent/autorouter.json", "/.pi/agent/autorouter.json",
                       "--ro-bind", ROOT.parent / ".pi/fallback-chains.json", "/.pi/fallback-chains.json"]
        if dispatch:
            return dispatch(box + ["/ai/scripts/native_dispatch.mjs"])
        return run(box + ["/ai/scripts/native_lab.mjs"])


if __name__ == "__main__":
    print(probe(Path.home(), load(ROOT / "orchestration.json")))
