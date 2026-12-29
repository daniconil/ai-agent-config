"""Plan by default. Only --run reads a task and starts a Codex process."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tomllib

from configuration import ROOT, audit, load, render
from storage import Store


def sandbox_options(mode):
    if mode != "workspace-write":
        return []
    return ["-c", "sandbox_workspace_write.exclude_slash_tmp=true",
            "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true"]


def command(config, role):
    settings = config["roles"][role]
    return ["codex", "exec", "--ignore-user-config", "--ignore-rules",
            "--ephemeral", "--no-subagents", "--web-search", "disabled",
            "--model", settings["model"], "--effort", settings["effort"],
            "--sandbox", settings["sandbox"], *sandbox_options(settings["sandbox"]), "-"]


def output(args):
    return subprocess.check_output(args, stderr=subprocess.STDOUT, text=True).strip()


def main():
    config = load(ROOT / "orchestration.json")
    files = render(config)
    parser = argparse.ArgumentParser(description="Ejecuta un rol en el directorio actual")
    parser.add_argument("role", choices=config["roles"])
    parser.add_argument("--run", action="store_true", help="Enviar la tarea de stdin a Codex")
    parser.add_argument("--public-file")
    parser.add_argument("--public-task", choices=config["projectPolicy"]["publicRead"]["tasks"])
    parser.add_argument("--file")
    parser.add_argument("--task", choices=config["projectPolicy"]["publicRead"]["tasks"])
    args = parser.parse_args()
    from public_read import classify, prepare, execute
    home = Path.home().resolve()
    policy = config["projectPolicy"]
    level = classify(home, Path.cwd(), policy)
    if level == "no-cloud":
        sys.exit("Proyecto sin nube")
    if args.file is not None or args.task is not None:
        if args.role != "READ" or not args.file or not args.task or args.public_file or args.public_task:
            parser.error("Usa READ --file ARCHIVO --task TAREA sin otras rutas")
        request = prepare(home, Path.cwd(), args.file, args.task, policy, auto=True)
        if "model" not in request:
            role = config["roles"]["READ"]
            request.update(model="openai-codex/" + role["model"], effort=role["effort"],
                           maxTokens=policy["publicRead"]["maxTokens"])
        return execute(request, args.task, args.run)
    if level == "sensitive":
        sys.exit("Proyecto sensible. Solo READ con --file y --task")
    if args.public_file is not None or args.public_task is not None:
        if args.role != "READ" or not args.public_file or not args.public_task:
            parser.error("READ requiere --public-file y --public-task para NVIDIA")
        request = prepare(home, Path.cwd(), args.public_file, args.public_task, policy)
        return execute(request, args.public_task, args.run)
    cmd = command(config, args.role)
    print(" ".join(cmd), file=sys.stderr)
    if not args.run:
        return 0
    store = Store(home, files)
    if store.changed or audit(home, config, "codex"):
        sys.exit("Perfiles o catálogo divergentes")
    if any(os.getenv(key) for key in ("CODEX_HOME", "OPENAI_BASE_URL", "OPENAI_API_KEY",
                                      "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")):
        sys.exit("Entorno alternativo de Codex bloqueado")
    if output(["codex", "--version"]) != "codex-cli "+load(ROOT / "versions.json")["codex"]:
        sys.exit("Versión de Codex sin validar")
    if output(["codex", "login", "status"]) != "Logged in using ChatGPT":
        sys.exit("Se requiere sesión ChatGPT")
    root = Path(output(["git", "rev-parse", "--show-toplevel"]))
    if Path.cwd() != root or (root / ".codex/config.toml").exists():
        sys.exit("Se requiere la raíz del proyecto sin overrides de Codex")
    if config["roles"][args.role]["sandbox"] == "workspace-write":
        gitdir = Path(output(["git", "rev-parse", "--absolute-git-dir"]))
        common = Path(output(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]))
        if gitdir == common or output(["git", "status", "--porcelain"]):
            sys.exit("Se requiere un worktree vinculado y limpio para escribir")
    task = sys.stdin.read().strip()
    if not task:
        sys.exit("Falta la tarea en stdin")
    profile = tomllib.loads(store.before[args.role.lower()+".toml"].decode())
    prompt = profile["developer_instructions"] + "\n\nTarea autorizada\n" + task
    result = subprocess.run(cmd, input=prompt, text=True, timeout=config["execution"]["timeoutSeconds"])
    return result.returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError, KeyError):
        sys.exit("Ejecución bloqueada o interrumpida. Sin reintento automático del lanzador.")
