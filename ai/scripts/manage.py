import argparse
import sys
import tomllib
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("Se necesita Python 3.11+")
try:
    from configuration import ROOT, audit, load, render
except ModuleNotFoundError:
    sys.exit("Falta jsonschema. Instala ai/requirements.txt en un entorno virtual.")
from storage import Store
from pi_install import PiStore, verify


def main():
    parser = argparse.ArgumentParser(description="Gestiona Pi y Codex y audita T3")
    parser.add_argument("--ai", action="store_true", help="Único ámbito gestionado")
    parser.add_argument("--tool", choices=["pi", "codex", "t3"])
    group = parser.add_mutually_exclusive_group()
    for action in ("check", "diff", "dry-run", "backup", "apply", "rollback", "validate", "probe"):
        group.add_argument("--"+action, dest="action", action="store_const", const=action)
    args = parser.parse_args()
    action = args.action or "check"
    config = load(ROOT / "orchestration.json")
    files = render(config)
    if action == "validate":
        print("Esquema, políticas, referencias Pi y perfiles TOML válidos")
        return 0
    home = Path.home().resolve()
    if action == "probe":
        if args.tool != "pi":
            parser.error("La prueba requiere --tool pi")
        from pi_experiment import experiment
        experiment(home, config)
        return 0
    if action in ("backup", "apply", "rollback"):
        if args.tool not in ("codex", "pi"):
            parser.error("Especifica --tool codex o --tool pi")
        store = PiStore(home, config) if args.tool == "pi" else Store(home, files)
        if action == "apply":
            if audit(home, config, args.tool):
                raise ValueError("Dependencias o catálogo incompatibles")
            if args.tool == "pi":
                verify(home, config, store.files)
            store.apply()
            if args.tool == "pi":
                installed = PiStore(home, config)
                try:
                    if installed.changed or installed.conflicts:
                        raise ValueError("Instalación de Pi inconsistente")
                    verify(home, config, installed.before)
                except BaseException:
                    if store.changed:
                        installed.rollback()
                    raise
            print(f"Archivos actualizados · {len(store.changed)}")
        elif action == "backup":
            print(store.snapshot().name)
        else:
            store.rollback()
            print("Aplicación restaurada")
        return 0
    drift = False
    for tool in [args.tool] if args.tool else ["pi", "t3", "codex"]:
        try:
            issues = audit(home, config, tool)
            if tool == "pi":
                pi = PiStore(home, config)
                issues += ["conflicto " + n for n in pi.conflicts]
                issues += ["actualizar " + n for n in pi.changed if n not in pi.conflicts]
        except (OSError, KeyError, TypeError, ValueError, AttributeError):
            issues = ["dependencia o configuración ausente o incompatible"]
        if tool == "codex":
            store = Store(home, files)
            for name in store.changed:
                status = "conflicto" if name in store.conflicts else "crear" if store.before[name] is None else "actualizar"
                issues.append(f"{status} {name}")
                if action == "diff":
                    try:
                        old = tomllib.loads((store.before[name] or b"").decode())
                        new = tomllib.loads(files[name].decode())
                        fields = sorted(k for k in new if old.get(k) != new[k])
                        if old.keys() - new.keys():
                            fields.append("campos locales")
                        print(name, "·", ", ".join(fields) or "formato o propiedad")
                    except ValueError:
                        print(name, "· contenido local incompatible")
        print(tool, "·", ", ".join(issues) or "sin diferencias gestionadas")
        drift |= bool(issues)
    return 2 if drift and action != "dry-run" else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        sys.exit(str(error) if type(error) is ValueError else "Configuración o destino incompatible")
