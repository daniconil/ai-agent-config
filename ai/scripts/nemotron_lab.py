"""Offline READ compatibility probe using only a synthetic fixture."""
import json
from pathlib import Path
import sys
import tempfile

from configuration import ROOT, load
from pi_experiment import sandbox, run
from read_lab import prepare


def probe(home, config):
    with tempfile.TemporaryDirectory(prefix="nemotron-") as directory:
        temp = Path(directory)
        project = prepare(temp, config, "READ")
        base = temp / "home/.pi/agent"
        model = config["projectPolicy"]["nemotronLab"]["model"]
        profile = base / "agents/read.md"
        text = profile.read_text().replace("openai-codex/" + config["roles"]["READ"]["model"], model)
        profile.write_text(text.replace("thinking: medium\n", ""))
        path = base / "settings.json"
        settings = load(path)
        settings["subagents"]["modelScope"]["allow"] = [model]
        path.write_text(json.dumps(settings))
        cmd = sandbox(home, temp)
        cmd[-1:-1] = ["--ro-bind", project, "/lab/project", "--ro-bind",
                       ROOT / "scripts/pi_read.mjs", "/read.mjs"]
        result = run(cmd + ["/read.mjs", "NEMOTRON"])
        if result["model"] != model or result["tools"] != ["read"] or not result["correct"]:
            raise ValueError("Perfil experimental incompatible")
        print("Nemotron · sesión local y lectura sintética verificadas sin inferencia")


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("Solo se admite el laboratorio sin red ni argumentos")
    probe(Path.home(), load(ROOT / "orchestration.json"))
