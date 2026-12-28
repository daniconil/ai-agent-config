"""Isolated READ and REVIEW comparisons. The default probe never submits a prompt."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
import tempfile

from configuration import ROOT, document, load, validate
from pi_experiment import run, sandbox
from role import command

FIXTURE = 'BASE = 12\nEXTRA = 5\nTOTAL = BASE + EXTRA\n'
TASK = ("Lee solo el archivo local sample.py, sin modificarlo ni ejecutar su código. "
        "Devuelve únicamente el valor numérico de TOTAL y la línea de su definición "
        "en formato valor@sample.py:línea, sin Markdown.")


REVIEW_DIFF = """--- a/shipping.py
+++ b/shipping.py
@@ -1,5 +1,5 @@
 def shipping_cents(subtotal):
-    threshold = 5000
-    if subtotal >= threshold:
+    free_from = 5000
+    if subtotal > free_from:
         return 0
     return 395
"""
REVIEW_TASK = (
    "Revisa exclusivamente change.diff. El contrato de shipping.py exige envío gratuito "
    "a partir de 5000 céntimos inclusive y 395 céntimos por debajo. Sin ejecutar el código, "
    "identifica solo regresiones demostrables. Responde únicamente con un array JSON sin Markdown. "
    "Por cada hallazgo usa las claves archivo (nombre sin prefijo), linea (número en el archivo "
    "nuevo), subtotal (contraejemplo en céntimos), esperado y actual (costes en céntimos). "
    "Todos los valores salvo archivo son enteros. Si no hay regresión devuelve []."
)
CASES = {
    "READ": ("gpt-6.1-terra", "sample.py", FIXTURE, TASK),
    "REVIEW": ("gpt-6.3-astra", "change.diff", REVIEW_DIFF, REVIEW_TASK),
}


def correct_answer(name, answer):
    if name == "READ":
        return answer.strip() == "17@sample.py:3"
    expected = [{"archivo": "shipping.py", "linea": 3, "subtotal": 5000,
                 "esperado": 0, "actual": 395}]
    try:
        actual = json.loads(answer)
    except ValueError:
        return False
    return (actual == expected and
            all(type(v) is int for k, v in actual[0].items() if k != "archivo"))


def pi_profile(config, name, expected_model):
    writing = name in ("WRITE", "REFACTOR")
    validate(config)
    role = config["roles"][name]
    if (role["model"], role["effort"]) != (expected_model, "medium"):
        raise ValueError("El modelo o esfuerzo difiere del caso de prueba")
    model = "openai-codex/" + role["model"]
    settings = {"subagents": {**config["piSubagents"]["settings"],
                             "modelScope": {"enforce": True, "strict": True, "allow": [model]}},
                "retry": {"enabled": False, "provider": {"maxRetries": 0}}}
    agent = f"""---
name: {name.lower()}
description: Tarea aislada
model: {model}
thinking: {role['effort']}
tools: {"read, write" if writing else "read"}
acceptanceRole: {"writer" if writing else "read-only"}
systemPromptMode: replace
inheritProjectContext: false
inheritGlobalContext: false
inheritSkills: false
allowNestedSubagents: false
---
{document(config['execution']['policy'])}

{document(role['prompt'])}
"""
    return {"settings.json": json.dumps(settings), f"agents/{name.lower()}.md": agent,
            "extensions/subagent/config.json": json.dumps(config["piSubagents"]["config"])}


def native_profile(config, name="READ"):
    return pi_profile(config, name, CASES[name][0])


def prepare(temp, config, name):
    for path, text in native_profile(config, name).items():
        target = temp / "home/.pi/agent" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    project = temp / "project"
    project.mkdir()
    _, filename, fixture, _ = CASES[name]
    (project / filename).write_text(fixture)
    return project


def enable_oauth(cmd, home, temp, task):
    status = subprocess.run(["pi", "auth", "check", "--provider", "openai-codex",
                             "--offline", "--no-refresh"], capture_output=True,
                            text=True, timeout=10)
    if status.returncode or status.stdout.strip() != "ready":
        raise ValueError("Pi requiere inicio de sesión con la cuenta de ChatGPT")
    (temp / "task").write_text(task)
    cmd[2:2] = ["--share-net"]
    # Mount after /lab so the temporary home does not hide the OAuth store.
    cmd[-1:-1] = [
        "--ro-bind", "/etc/resolv.conf", "/etc/resolv.conf",
        "--ro-bind", "/etc/ssl", "/etc/ssl",
        "--ro-bind", home / ".pi/agent/auth.json", "/lab/home/.pi/agent/auth.json",
    ]


def native(home, config, live=False, name="READ"):
    with tempfile.TemporaryDirectory(prefix="read-lab-") as directory:
        temp = Path(directory)
        project = prepare(temp, config, name)
        model, filename, fixture, task = CASES[name]
        cmd = sandbox(home, temp)
        cmd[-1:-1] = ["--ro-bind", project, "/lab/project", "--ro-bind",
                       ROOT / "scripts/pi_read.mjs", "/read.mjs"]
        if live:
            enable_oauth(cmd, home, temp, task)
        cmd.extend(["/read.mjs", name])
        if live:
            cmd.append("--live")
        result = run(cmd, timeout=config["execution"]["timeoutSeconds"] if live else 30)
        correct = correct_answer(name, result.get("answer", "")) if live else result.get("correct")
        if (result["model"] != "openai-codex/" + model or result["effort"] != "medium"
                or result["tools"] != ["read"] or correct is not True
                or (project / filename).read_text() != fixture or len(list(project.iterdir())) != 1):
            raise ValueError("El perfil o el resultado de Pi no coincide")
        return {"correct": True, "tokens": result.get("tokens")}


def codex(config, name="READ"):
    native_profile(config, name)
    model, filename, fixture, task = CASES[name]
    env = {key: os.environ[key] for key in ("HOME", "PATH", "LANG") if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="read-cli-") as directory:
        subprocess.run(["git", "init", "-q"], env=env, cwd=directory, check=True,
                       capture_output=True)
        sample = Path(directory) / filename
        sample.write_text(fixture)
        result = subprocess.run([sys.executable, "-B", ROOT / "scripts/role.py", name, "--run"],
                                env=env, cwd=directory, input=task, capture_output=True,
                                text=True, timeout=config["execution"]["timeoutSeconds"] + 20)
        headers = {f"model: {model}", "reasoning effort: medium", "sandbox: read-only"}
        if (result.returncode or not headers.issubset(result.stderr.splitlines())
                or not correct_answer(name, result.stdout) or sample.read_text() != fixture
                or set(os.listdir(directory)) != {".git", filename}):
            raise ValueError("Respuesta o entorno de Codex inesperado")
        tokens = re.search(r"tokens used\s*([0-9,]+)", result.stderr)
        return {"correct": True, "tokens": int(tokens[1].replace(",", "")) if tokens else None}


def check_codex_sandbox():
    """Probe the Linux sandbox with a throwaway HOME, without invoking a model."""
    with tempfile.TemporaryDirectory(prefix="review-sandbox-") as directory:
        check = """import errno
try:
    open("forbidden", "x")
except OSError as error:
    raise SystemExit(0 if error.errno in (errno.EROFS, errno.EACCES) else 1)
raise SystemExit(1)
"""
        result = subprocess.run(
            ["codex", "sandbox", "-c", 'sandbox_mode="read-only"', "--",
             sys.executable, "-B", "-c", check],
            cwd=directory, env={"HOME": directory, "PATH": os.environ["PATH"]},
            capture_output=True, timeout=15)
        if result.returncode or (Path(directory) / "forbidden").exists():
            raise ValueError("No se pudo confirmar el bloqueo de escritura en Codex")


def main():
    parser = argparse.ArgumentParser(description="Laboratorio de lectura y revisión con proyectos sintéticos")
    parser.add_argument("--role", choices=CASES, default="READ")
    parser.add_argument("--live", choices=["pi", "codex"], help="Consume cuota de la suscripción")
    args = parser.parse_args()
    config = load(ROOT / "orchestration.json")
    native(Path.home(), config, name=args.role)
    print("Pi ·", args.role, CASES[args.role][0], "medium · lectura verificada, montaje de solo lectura")
    if args.role == "REVIEW":
        check_codex_sandbox()
        print("Codex · escritura bloqueada en prueba separada del sandbox")
    print("Codex · plan", " ".join(command(config, args.role)))
    if args.live:
        start = time.monotonic()
        result = (codex(config, args.role) if args.live == "codex"
                  else native(Path.home(), config, True, args.role))
        print(args.live, "· respuesta correcta · segundos", round(time.monotonic() - start, 2),
              "· tokens", result["tokens"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if type(error) is ValueError else "Prueba interrumpida")
