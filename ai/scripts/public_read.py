"""Opt-in public READ. No repository mount or automatic escalation."""
import json
import os
import re
import subprocess
from pathlib import Path
import tempfile
import time

from configuration import ROOT, SECRET, unique
from pi_experiment import sandbox, run
from storage import read

TASKS = {"overview": "Resume las responsabilidades del archivo.",
         "dependencies": "Identifica dependencias y su uso.",
         "documentation": "Resume la documentación y sus requisitos."}


def classify(home, root, policy):
    rules = policy["classification"]
    level = rules["default"]
    for folder in (root, *root.parents):
        if os.path.lexists(folder / policy["denyMarker"]):
            return "no-cloud"
        if os.path.lexists(folder / rules["sensitiveMarker"]):
            level = "sensitive"
    if level == "sensitive":
        return level
    allow = home / rules["publicList"]
    if not os.path.lexists(allow):
        return level
    if allow.resolve() != allow or allow.stat().st_mode & 0o077:
        raise ValueError("Permisos de autorización inválidos")
    projects = json.loads(read(allow), object_pairs_hook=unique)
    if not isinstance(projects, list) or not all(isinstance(x, str) and Path(x).is_absolute() for x in projects):
        raise ValueError("Lista de proyectos inválida")
    return "public" if str(root) in projects else level


def published(root, relative, data, ref):
    def git(*args, stdin=None):
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=root,
                                       env={"PATH": os.environ["PATH"], "GIT_NO_LAZY_FETCH": "1",
                                            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"},
                                       input=stdin, timeout=5, stderr=subprocess.DEVNULL).strip()
    if Path(os.fsdecode(git("rev-parse", "--show-toplevel"))) != root:
        raise ValueError("Se requiere la raíz del proyecto")
    oid = git("rev-parse", "--verify", ref + ":" + relative)
    # Compare raw bytes. Do not invoke filters or trust the working tree status.
    return git("hash-object", "--stdin", stdin=data) == oid


def prepare(home, root, filename, task, policy, *, auto=False):
    route = policy["publicRead"]
    path = root / filename
    if (task not in route["tasks"] or Path(filename).is_absolute() or path.resolve() != path
            or not path.is_relative_to(root) or any(p.startswith(".") for p in Path(filename).parts)
            or re.search(r"(?i)(secret|credential|password|token|private[._-]?key|node_modules|/vendor/)", "/" + filename)
            or path.suffix.lower() not in {".md", ".py", ".js", ".ts", ".rs", ".go", ".java", ".astro"}):
        raise ValueError("Archivo o tarea fuera de alcance")
    level = classify(home, root, policy)
    nested = classify(home, path.parent, policy)
    if "no-cloud" in (level, nested) or (not auto and level != "public"):
        raise ValueError("Proyecto sin autorización")
    if nested == "sensitive":
        level = nested
    if path.stat().st_size > route["maxBytes"]:
        raise ValueError("Archivo demasiado grande")
    data = read(path)
    if not data or len(data) > route["maxBytes"]:
        raise ValueError("Tamaño inválido")
    content = data.decode()
    if SECRET.search(content) or "\0" in content:
        raise ValueError("Contenido bloqueado")
    if level == "public":
        deployment = policy["nativeRead"]["deployment"]
        if not deployment["enabled"] or os.path.lexists(home / deployment["disableMarker"]):
            raise ValueError("Nemotron desactivado")
        if not published(root, str(path.relative_to(root)), data, policy["classification"]["publicRef"]):
            raise ValueError("Contenido distinto del publicado")
    elif not auto:
        raise ValueError("Se requiere proyecto público")
    else:
        return dict(task=TASKS[task], content=content)
    return dict(model=route["model"], maxTokens=route["maxTokens"], task=TASKS[task], content=content)


def invoke(home, request, live):
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        (temp / "project").mkdir()
        (temp / "home/.pi/agent").mkdir(parents=True)
        (temp / "request.json").write_text(json.dumps(request))
        cmd = sandbox(home, temp)
        cmd[-1:-1] = ["--ro-bind", ROOT / "scripts/public_read.mjs", "/public.mjs"]
        if live:
            cmd[2:2] = ["--share-net"]
            for src, dst in [("/etc/resolv.conf", "/etc/resolv.conf"), ("/etc/ssl", "/etc/ssl"),
                             (home / ".pi/agent/auth.json", "/lab/home/.pi/agent/auth.json")]:
                cmd[-1:-1] = ["--ro-bind", src, dst]
        result = run(cmd + ["/public.mjs", "--run" if live else "--plan"], timeout=90)
        if result["model"] != request["model"]:
            raise ValueError("Modelo inesperado")
        return result


def execute(request, task, live):
    home = Path.home().resolve()
    if not live:
        print("Plan sin red", invoke(home, request, False)["model"], task)
        return 0
    directory = home / ".local/state/config-sync"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(directory / "project-read.jsonl", os.O_APPEND | os.O_CREAT |
                           os.O_WRONLY | os.O_NOFOLLOW, 0o600), "a") as log:
        event = dict(model=request["model"], task=task, time=int(time.time()), status="unknown", tokens=None)
        start = time.monotonic()
        try:
            result = invoke(home, request, True)
            event.update(status=result["status"], tokens=result["tokens"])
        finally:
            event["latencyMs"] = round((time.monotonic() - start) * 1000)
            print(json.dumps(event), file=log)
    if result["status"] != "stop":
        raise ValueError("Respuesta incompleta")
    print("".join(c for c in result["text"] if c.isprintable() or c in "\n\t"))
    return 0
