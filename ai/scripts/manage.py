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


def main():
    parser = argparse.ArgumentParser(description="Audita Pi y T3 y gestiona perfiles aislados de Codex")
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
        if args.tool != "codex":
            parser.error("Especifica --tool codex. Pi y T3 son de solo lectura.")
        store = Store(home, files)
        if action == "apply":
            if audit(home, config, "codex"):
                raise ValueError("Catálogo incompatible")
            store.apply()
            print(f"Perfiles actualizados · {len(store.changed)}")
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
