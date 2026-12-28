"""Linux-only compatibility probe. Never load a plugin on the host."""
import json
from pathlib import Path
import subprocess
import tempfile

from configuration import ROOT, load

MODULES = "/opt/ext/node_modules/"
SUB = MODULES + "pi-subagents/"
ACTIVE = {"subagent", "subagent_supervisor", "bg_wait", "contact_supervisor"}
TOOLS = ACTIVE | {"subagent_launch", "subagents_enable"}


def profile(config, enabled):
    policy = config["piSubagents"]
    settings = {"defaultProvider": "autorouter", "defaultModel": "tiered"}
    result = {"agent/autorouter.json": config["piBaseline"]["router"],
              "fallback-chains.json": config["piBaseline"]["chains"],
              "agent/settings.json": settings}
    if enabled:
        settings["subagents"] = policy["settings"]
        result["agent/extensions/subagent/config.json"] = policy["config"]
    return result


def sandbox(home, temp):
    base = home / ".pi/agent"
    versions = load(ROOT / "versions.json")
    version = (base / "install/current-version").read_text().strip()
    if version != versions["pi"] or version != "1.12.0":
        raise ValueError("Versión de Pi no verificada")
    runtime = base / "install/releases" / version / "node_modules"
    modules = base / "npm/node_modules"
    for package, expected in versions["packages"].items():
        if load(modules / package / "package.json")["version"] != expected:
            raise ValueError("Versión incompatible de " + package)
    return ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
            "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
            "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--ro-bind", runtime, "/opt/pi/node_modules",
            "--ro-bind", modules, "/opt/ext/node_modules",
            "--ro-bind", ROOT / "scripts/pi_probe.mjs", "/probe.mjs",
            "--ro-bind", ROOT / "scripts/pi_simulate.mjs", "/simulate.mjs",
            "--bind", temp, "/lab", "--chdir", "/lab/project",
            "--clearenv", "--setenv", "HOME", "/lab/home",
            "--setenv", "PATH", "/usr/bin", "--setenv", "PI_OFFLINE", "1",
            "--setenv", "PI_SUBAGENT_PI_BINARY", "/lab/fake-pi",
            "/usr/bin/node"]


def run(cmd, timeout=30):
    try:
        result = subprocess.run(cmd, env={}, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=timeout, text=True)
    except subprocess.TimeoutExpired:
        raise ValueError("Se agotó el tiempo de la prueba aislada") from None
    records = [line for line in result.stdout.splitlines() if line.startswith("PI_PROBE=")]
    if result.returncode or len(records) != 1:
        raise ValueError("Prueba aislada fallida")
    return json.loads(records[0].split("=", 1)[1])


def start(home, config, enabled):
    with tempfile.TemporaryDirectory(prefix="pi-lab-") as directory:
        temp = Path(directory)
        (temp / "project").mkdir()
        for filename, value in profile(config, enabled).items():
            target = temp / "home/.pi" / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(value))
        fake = temp / "fake-pi"
        fake.write_text('#!/bin/sh\ntest "$#" = 1 && test "$1" = probe || exit 1\necho simulated\n')
        fake.chmod(0o700)
        box = sandbox(home, temp)
        args = ["/opt/pi/node_modules/.bin/pi", "--offline", "--mode", "rpc",
                "--no-session", "-ne", "-ns", "-np", "-nc", "--no-themes",
                "-e", MODULES + "@coresofthq/pi-litellm-autorouter/src/index.ts",
                "-e", MODULES + "pi-fallback-provider/dist/index.js"]
        simulation = run(box + ["/simulate.mjs"])
        if not simulation["simulated"]:
            raise ValueError("Falló la simulación del proceso hijo")
        if enabled:
            args.extend(["-e", SUB + "bundle/index.js"])
            if simulation["count"] or simulation["config"] != config["piSubagents"]["config"]:
                raise ValueError("Agentes o límites inesperados en el entorno de prueba")
        elif simulation["count"] != 13 or simulation["config"]:
            raise ValueError("Control de descubrimiento de agentes inesperado")
        return run(box + args + ["-e", "/probe.mjs"])


def compare(before, after):
    for run_data in (before, after):
        if (run_data["selected"] != "autorouter/tiered"
                or set(run_data["models"]) != {"autorouter/tiered", "fallback/simple"}
                or run_data["commands"] != ["autorouter"]):
            raise ValueError("Cambio en el router, fallback o comandos")
    for field, added in (("tools", TOOLS), ("active", ACTIVE)):
        original = set(before[field])
        current = set(after[field])
        if (original & TOOLS or current != original | added
                or len(current) != len(after[field]) or len(original) != len(before[field])):
            raise ValueError("Colisión o cambio inesperado de herramientas")


def experiment(home, config):
    if config["piSubagents"]["mode"] != "isolated":
        raise ValueError("Solo se admite el modo aislado")
    before = start(home, config, False)
    after = start(home, config, True)
    compare(before, after)
    print("Pi aislado · autorouter/tiered y fallback/simple conservados")
    print("Herramientas añadidas activas ·", ", ".join(sorted(ACTIVE)))
    print("Registradas e inactivas ·", ", ".join(sorted(TOOLS - ACTIVE)))
    print("Agentes descubiertos · 13 de control, 0 con la política experimental")
    print("Configuración leída y proceso simulado correctos. Entornos temporales eliminados.")
