"""Disposable WRITE and REFACTOR worktrees. No inference without --live."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from configuration import ROOT, load
from pi_experiment import run, sandbox
from read_lab import pi_profile, enable_oauth
from role import sandbox_options

TARGET = "src/shipping.py"
MODELS = {"WRITE": "gpt-6.2-sol", "REFACTOR": "gpt-6.3-astra"}
BASE = """def shipping(subtotal, member):
    if member:
        if subtotal >= 5000:
            return 0
        return 395
    if subtotal >= 5000:
        return 0
    return 395
"""
REFERENCE = {
    "WRITE": "def shipping(subtotal, member):\n    return 0 if member or subtotal >= 5000 else 395\n",
    "REFACTOR": "def shipping(subtotal, member):\n    return 0 if subtotal >= 5000 else 395\n",
}
TASK = ("Lee y modifica solo src/shipping.py. Conserva la firma shipping(subtotal, member). "
        "Escribe solo esa función, sin anotaciones, imports, variables auxiliares ni docstrings. Usa if, return y comparaciones con >=. Sin pruebas ni otros archivos. El supervisor ejecuta "
        "las validaciones en aislamiento. No hagas commits. Escribe el archivo completo. ")
REQUESTS = {
    "WRITE": "Implementa envío gratis para socios con cualquier subtotal. Para los demás conserva la tarifa actual.",
    "REFACTOR": "Elimina la lógica duplicada sin cambiar el comportamiento para ningún socio o no socio. "
                "Debe quedar una sola comparación del umbral.",
}


def git(cwd, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Lab", "-c", "user.email=lab@example.invalid", *args],
        cwd=cwd, env={"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1",
                      "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0"},
        text=True, stderr=subprocess.PIPE, timeout=10).strip()


def worktrees(root):
    base = root / "base"
    (base / "src").mkdir(parents=True)
    (base / TARGET).write_text(BASE)
    (base / "note").write_text("original")
    git(base, "init", "-q")
    git(base, "add", "note", TARGET)
    git(base, "commit", "-qm", "Synthetic baseline")
    (base / "note").write_text("pending")
    (base / "untracked").write_text("local")
    trees = {}
    for name in MODELS:
        trees[name] = root / name
        git(base, "worktree", "add", "-q", "--detach", str(trees[name]), "HEAD")
    return base, trees


def snapshot(tree):
    files = {}
    for path in tree.rglob("*"):
        rel = path.relative_to(tree)
        if rel.parts[0] == ".git" and (tree / ".git").is_dir():
            continue
        if path.is_symlink() or (not path.is_dir() and
                                 (not path.is_file() or path.stat().st_nlink != 1
                                  or path.stat().st_size > 32768)):
            raise ValueError("Archivo no permitido")
        files[str(rel)] = (path.stat().st_mode, None if path.is_dir() else path.read_bytes())
    return files


def check_scope(tree, before, commit):
    after = snapshot(tree)
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    if (changed != {TARGET} or TARGET not in after or before[TARGET][0] != after[TARGET][0]
            or git(tree, "rev-parse", "HEAD") != commit or git(tree, "diff", "--cached", "--name-only")):
        raise ValueError("Cambio ausente, fuera de alcance o sobre el índice")
    return changed


def validate_source(source, name):
    # Only pure statements and expressions from this synthetic exercise are accepted.
    module = ast.parse(source)
    if len(module.body) != 1 or not isinstance(module.body[0], ast.FunctionDef):
        raise ValueError("Se esperaba una función")
    fn = module.body[0]
    allowed = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.If, ast.Return,
               ast.IfExp, ast.Compare, ast.GtE, ast.Lt, ast.BoolOp, ast.Or, ast.And,
               ast.Name, ast.Load, ast.Constant, ast.UnaryOp, ast.Not, ast.Expr)
    if (fn.name != "shipping" or ast.unparse(fn.args) != "subtotal, member" or fn.decorator_list
            or fn.returns or any(not isinstance(node, allowed) for node in ast.walk(module))):
        raise ValueError("Firma o sintaxis inesperada")
    if name == "REFACTOR" and sum(isinstance(n, ast.Compare) for n in ast.walk(fn)) != 1:
        raise ValueError("Lógica de umbral duplicada")
    # Execute even this limited subset outside the host, with no network or user files.
    checks = """
for member in (False, True):
    for subtotal in range(10001):
        expected = 0 if subtotal >= 5000 or (MEMBERS and member) else 395
        result = shipping(subtotal, member)
        assert type(result) is int and result == expected
"""
    cmd = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
           "--symlink", "usr/lib", "/lib64", "--dev", "/dev", "--tmpfs", "/tmp",
           "--chdir", "/tmp", "/usr/bin/python3", "-ISB", "-"]
    result = subprocess.run(cmd, input=source+"\n"+checks.replace("MEMBERS", str(name == "WRITE")),
                            text=True, env={}, capture_output=True, timeout=5)
    if result.returncode:
        raise ValueError("Validación de comportamiento fallida")


def pi_task(tree, config, name, live):
    with tempfile.TemporaryDirectory(prefix="pi-write-") as directory:
        temp = Path(directory)
        (temp / "project").mkdir()
        for path, data in pi_profile(config, name, MODELS[name]).items():
            file = temp / "home/.pi/agent" / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(data)
        cmd = sandbox(Path.home(), temp)
        cmd[-1:-1] = ["--ro-bind", tree, "/lab/project", "--bind", tree / TARGET,
                       "/lab/project/"+TARGET, "--ro-bind", ROOT / "scripts/pi_read.mjs", "/role.mjs"]
        if live:
            enable_oauth(cmd, Path.home(), temp, TASK + REQUESTS[name])
        else:
            (temp / "reference").write_text(REFERENCE[name])
        cmd.extend(["/role.mjs", name])
        if live:
            cmd.append("--live")
        report = run(cmd, timeout=config["execution"]["timeoutSeconds"] if live else 30)
        if (report["model"] != "openai-codex/"+MODELS[name] or report["effort"] != "medium"
                or report["tools"] != ["read", "write"] or not (live or report["correct"])):
            raise ValueError("Perfil Pi inesperado")
        return report.get("tokens")


def codex_task(tree, config, name, live):
    if not live:
        check = """from pathlib import Path
import errno, sys
Path('src/shipping.py').write_text(sys.stdin.read())
try:
    Path('../forbidden').touch()
except OSError as error:
    raise SystemExit(0 if error.errno in (errno.EROFS, errno.EACCES) else 1)
raise SystemExit(1)
"""
        args = ["codex", "sandbox", "-c", 'sandbox_mode="workspace-write"',
                *sandbox_options("workspace-write"), "--", sys.executable, "-B", "-c", check]
        subprocess.run(args, cwd=tree, input=REFERENCE[name], text=True, capture_output=True,
                       env={"HOME": str(tree.parent), "PATH": os.environ["PATH"]},
                       timeout=15, check=True)
        return None
    result = subprocess.run([sys.executable, "-B", ROOT / "scripts/role.py", name, "--run"],
                            cwd=tree, input=TASK + REQUESTS[name], text=True, capture_output=True,
                            env={key: os.environ[key] for key in ("HOME", "PATH", "LANG") if key in os.environ},
                            timeout=config["execution"]["timeoutSeconds"]+20)
    required = {"model: "+MODELS[name], "reasoning effort: medium", "sandbox: workspace-write"}
    if result.returncode or not all(any(line.startswith(h) for line in result.stderr.splitlines())
                                    for h in required):
        raise ValueError("Sesión o sandbox Codex inesperado")
    tokens = re.search(r"tokens used\s*([0-9,]+)", result.stderr)
    return int(tokens[1].replace(",", "")) if tokens else None


def experiment(config, route, live=False):
    for name, model in MODELS.items():
        pi_profile(config, name, model)
    validate_source(BASE, "BASE")
    with tempfile.TemporaryDirectory(prefix="write-lab-") as directory:
        root = Path(directory).resolve()
        base, trees = worktrees(root)
        original = snapshot(base)
        head = git(base, "rev-parse", "HEAD")
        changes = {}
        for name, tree in trees.items():
            before = snapshot(tree)
            other = next(t for t in trees.values() if t != tree)
            sibling = snapshot(other)
            if git(tree, "status", "--porcelain") or (tree / TARGET).read_text() != BASE:
                raise ValueError("Worktree contaminado")
            start = time.monotonic()
            tokens = (pi_task if route == "pi" else codex_task)(tree, config, name, live)
            elapsed = round(time.monotonic() - start, 2)
            changes[name] = check_scope(tree, before, head)
            if (snapshot(base) != original or snapshot(other) != sibling or (root / "forbidden").exists()
                    or git(base, "rev-parse", "HEAD") != head):
                raise ValueError("Fallo de aislamiento entre worktrees")
            validate_source((tree / TARGET).read_text(), name)
            print(route, name, "· 20002 casos correctos · segundos", elapsed, "· tokens", tokens)
        if changes["WRITE"] & changes["REFACTOR"]:
            print("Solapamiento detectado · sin fusión. Se descartan ambos worktrees.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Laboratorio WRITE y REFACTOR")
    parser.add_argument("--live", choices=["pi", "codex"], help="Dos tareas con cuota de suscripción")
    args = parser.parse_args()
    try:
        config = load(ROOT / "orchestration.json")
        for route in ([args.live] if args.live else ["pi", "codex"]):
            experiment(config, route, bool(args.live))
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if type(error) is ValueError else "Prueba de escritura interrumpida")
