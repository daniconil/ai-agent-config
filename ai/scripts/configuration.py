"""Offline compilation. Never import or execute the local tools here."""
import json
import re
import tomllib
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
PI_FILES = {"router": ".pi/agent/autorouter.json", "chains": ".pi/fallback-chains.json"}
SECRET = re.compile(
    r"(?i)(?:-----BEGIN [^-]*PRIVATE KEY|(?:gh[pousr]_|github_pat_|sk-)[\w-]{16,}"
    r"|(?:password|token|secret|api[_-]?key)\b[\"']?\s*[:=]\s*[\"']?[\w-]{10,})"
)


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Clave JSON duplicada")
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_text(), object_pairs_hook=unique)


def document(relative):
    path = ROOT / relative
    if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
        raise ValueError("Referencia externa")
    text = path.read_text().strip()
    if not text or SECRET.search(text):
        raise ValueError(f"Documento vacío o sensible en {relative}")
    return text


def validate(config):
    schema = load(ROOT / "schemas/orchestration.schema.json")
    Draft202012Validator.check_schema(schema)
    error = next(Draft202012Validator(schema).iter_errors(config), None)
    if error:
        raise ValueError(f"Política inválida en {error.json_path}")
    if SECRET.search(json.dumps(config)):
        raise ValueError("Posible secreto en la configuración")
    policy = config["piSubagents"]["config"]
    parallel = policy["parallel"]
    if (parallel["concurrency"] > parallel["maxTasks"]
            or parallel["maxTasks"] > policy["maxSubagentSpawnsPerSession"]
            or policy["maxActiveAsyncRunsPerSession"] > policy["maxSubagentSpawnsPerSession"]):
        raise ValueError("Límites de delegación incompatibles")
    if load(ROOT / "versions.json")["packages"]["pi-subagents"] != "0.87.0":
        raise ValueError("Versión de pi-subagents sin validar para el experimento")
    document(config["coordinator"]["prompt"])
    document(config["execution"]["policy"])
    for role in config["roles"].values():
        document(role["prompt"])
    for key, name in PI_FILES.items():
        if config["piBaseline"][key] != load(ROOT.parent / name):
            raise ValueError(f"Referencia histórica distinta en {name}")


def render(config):
    validate(config)
    execution = config["execution"]
    policy = document(execution["policy"])
    files = {}
    for role, settings in config["roles"].items():
        name = role.lower()
        task = document(settings["prompt"])
        data = dict(name=name, description=task.split(".")[0],
                    model=settings["model"], model_reasoning_effort=settings["effort"],
                    developer_instructions=policy + "\n\n" + task)
        text = "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n"
                       for key, value in data.items())
        if tomllib.loads(text) != data:
            raise ValueError("Conversión TOML incorrecta")
        files[f"{name}.toml"] = text.encode()
    return files


def registered(settings, package):
    for entry in settings.get("packages", []):
        source = entry.get("source") if isinstance(entry, dict) else entry
        if isinstance(source, str) and (source == "npm:"+package or source.startswith("npm:"+package+"@")):
            return True
    return False


def audit(home, config, tool):
    issues = []
    versions = load(ROOT / "versions.json")
    if tool == "pi":
        base = home / ".pi/agent"
        settings = load(base / "settings.json")
        if (settings.get("defaultProvider"), settings.get("defaultModel")) != ("autorouter", "tiered"):
            issues.append("modelo inicial")
        if (base / "install/current-version").read_text().strip() != versions["pi"]:
            issues.append("versión Pi")
        for package, version in versions["packages"].items():
            if load(base / "npm/node_modules" / package / "package.json")["version"] != version:
                issues.append(package)
            if package != "pi-subagents" and not registered(settings, package):
                issues.append(package)
        models = load(base / "models-store.json")["openai-codex"]["models"]
        for name, spec in config["roles"].items():
            if not any(m["id"] == spec["model"] and (m.get("thinkingLevelMap") or {}).get(spec["effort"])
                       for m in models):
                issues.append("modelo o razonamiento Pi incompatible para " + name)
        for target in config["piBaseline"]["router"]["tiers"].values():
            if not any(m["id"] == target["model"].split("/", 1)[1] and
                       target["thinkingLevel"] in (m.get("thinkingLevelMap") or {}) for m in models):
                issues.append("tier incompatible " + target["model"])
    if tool == "t3":
        base = home / ".t3/userdata"
        settings = load(base / "settings.json")
        if (base / "desktop-last-started-version").read_text().strip() != versions["t3"]:
            issues.append("versión T3")
        driver = config["t3"]["driver"]
        if not any(p.get("driver") == driver and p.get("enabled")
                   for p in settings["providerInstances"].values()):
            issues.append("driver Codex")
        if settings["defaultModelSelection"].get("model") not in {r["model"] for r in config["roles"].values()}:
            print("T3 · el modelo general difiere de los asignados a los roles")
    if tool == "codex":
        catalog = load(home / ".codex/models_cache.json")
        levels = {m["slug"]: {v["effort"] for v in m["supported_reasoning_levels"]}
                  for m in catalog["models"]}
        for name, role in config["roles"].items():
            if role["effort"] not in levels.get(role["model"], set()):
                issues.append(f"{name} · modelo o razonamiento ausente del catálogo")
    return issues
