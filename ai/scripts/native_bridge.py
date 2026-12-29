"""Private subprocess entry point for the managed Pi subagent tool."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from configuration import ROOT, load
from public_read import classify, execute, prepare


def route(home, root, policy, task, filename):
    level = classify(home, root, policy)
    if level in ("sensitive", "no-cloud"):
        raise ValueError("Proyecto restringido")
    if level != "public":
        return None
    return prepare(home, root, filename, task, policy)


if __name__ == "__main__":
    task, filename = sys.argv[1:]
    request = route(Path.home(), Path.cwd(), load(ROOT / "project.json"), task, filename)
    if request is None:
        print("DEFAULT")
    else:
        print("PUBLIC")
        execute(request, task, True)
