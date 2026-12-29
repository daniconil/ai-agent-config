"""Install only the managed Pi files. Keep unrelated settings local."""
import json
from pathlib import Path
import tempfile

from configuration import ROOT, load, document, registered, unique
from storage import read, write, digest

SETTINGS = "settings.json"
RULES = "extensions/subagent/config.json"
PACKAGE = "pi-subagents"


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def generate(config):
    files = {RULES: encode(config["piSubagents"]["config"]),
             "extensions/config-sync-policy.ts": (ROOT / "scripts/pi_parent.mjs").read_bytes(),
             "agents/config-sync-guard.mjs": (ROOT / "scripts/pi_child.mjs").read_bytes()}
    parent = "extensions/config-sync-policy.ts"
    files[parent] = files[parent].replace(b"export default function policy", b"function policy")
    files[parent] += (ROOT / "scripts/pi_bridge.mjs").read_bytes()
    for name in ("native_bridge.py", "public_read.py", "public_read.mjs", "configuration.py",
                 "storage.py", "pi_experiment.py", "pi_probe.mjs", "pi_simulate.mjs"):
        files["config-sync/scripts/" + name] = (ROOT / "scripts" / name).read_bytes()
    files["config-sync/project.json"] = encode(config["projectPolicy"])
    files["config-sync/versions.json"] = (ROOT / "versions.json").read_bytes()
    files["autorouter.json"] = encode(config["piBaseline"]["router"])
    files["fallback-chains.json"] = encode(config["piBaseline"]["chains"])
    scopes = {}
    for role, spec in config["roles"].items():
        name = role.lower()
        model = "openai-codex/" + spec["model"]
        scopes[name] = {"allow": [model]}
        writer = spec["sandbox"] == "workspace-write"
        task = document(spec["prompt"])
        files[f"agents/{name}.md"] = f"""---
name: {name}
description: {task.split('.')[0]}
model: {model}
thinking: {spec['effort']}
tools: {"read, write, edit" if writer else "read"}
acceptanceRole: {"writer" if writer else "read-only"}
extensions: ./config-sync-guard.mjs
systemPromptMode: replace
inheritProjectContext: false
inheritGlobalContext: false
inheritSkills: false
allowNestedSubagents: false
---
{document(config['execution']['policy'])}

{task}
""".encode()
    scope = dict(enforce=True, strict=True, agents=scopes,
                 allow=sorted({rule["allow"][0] for rule in scopes.values()}))
    version = load(ROOT / "versions.json")["packages"][PACKAGE]
    package = {"source": f"npm:{PACKAGE}@{version}", "skills": [], "prompts": [], "extensions": []}
    return files, package, dict(config["piSubagents"]["settings"], modelScope=scope)


def matching(entry):
    return any(registered({"packages": [entry]}, p) for p in (PACKAGE, "pi-fallback-provider"))


def projected(settings):
    return {"packages": [p for p in settings["packages"] if matching(p)],
            "subagents": settings.get("subagents")}


class PiStore:
    def target(self, name):
        return (self.base.parent if name == "fallback-chains.json" else self.base) / name

    def __init__(self, home, config):
        self.home = home
        self.base = home / ".pi/agent"
        self.state = home / ".local/state/config-sync/pi"
        self.files, package, policy = generate(config)
        paths = [self.target(name) for name in [*self.files, SETTINGS]] + [self.state]
        if any(path.resolve() != path for path in paths):
            raise ValueError("Enlace en destino Pi")
        self.before = {name: read(self.target(name)) for name in [*self.files, SETTINGS]}
        self.settings = json.loads(self.before[SETTINGS], object_pairs_hook=unique)
        current = projected(self.settings)
        self.desired = {"packages": [package], "subagents": policy}
        self.changed = [n for n, data in self.files.items() if self.before[n] != data]
        if current != self.desired:
            self.changed.append(SETTINGS)
        else:
            self.files[SETTINGS] = self.before[SETTINGS]
        self.pointer = self.state / "latest"
        self.last = read(self.pointer)
        self.folder = self.state / self.last.decode() if self.last else None
        if self.folder and (self.folder.parent != self.state or self.folder.is_symlink()
                            or not self.folder.name.startswith("backup-")):
            raise ValueError("Respaldo de Pi no válido")
        known = load(self.folder / "manifest.json")["after"] if self.folder else {
            **{name: None for name in self.before}, SETTINGS: {"packages": [], "subagents": None}}
        actual = self.signature(self.before)
        # Only adopt the reviewed legacy baseline, never unknown local customizations.
        legacy = {"autorouter.json": "ce008a8bc404e143b319ab53e559980901656f9425f15631277e5f8c9e7d3568",
                  "fallback-chains.json": "39c7bfc9ea5664abd9b58cd72ca2aa7ffdc492cffb9ff29831ab318de290d726"}
        if not self.folder or "autorouter.json" not in known:
            for name, fingerprint in legacy.items():
                if actual[name] == fingerprint:
                    known[name] = fingerprint
            if known.get("fallback-chains.json") == legacy["fallback-chains.json"]:
                packages = actual[SETTINGS]["packages"]
                if "npm:pi-fallback-provider" in packages:
                    packages.remove("npm:pi-fallback-provider")
        self.conflicts = [n for n, h in actual.items() if known.get(n) != h]
        if SETTINGS in self.changed:
            self.files[SETTINGS] = self.merge(self.desired)

    def merge(self, fields):
        updated = dict(self.settings)
        updated["packages"] = [p for p in updated["packages"] if not matching(p)] + fields["packages"]
        if fields["subagents"] is None:
            updated.pop("subagents", None)
        else:
            updated["subagents"] = fields["subagents"]
        return encode(updated)

    def signature(self, files):
        return {name: projected(json.loads(data)) if name == SETTINGS else digest(data)
                for name, data in files.items()}

    def snapshot(self):
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix="backup-", dir=self.state))
        for name, data in self.before.items():
            if data is not None:
                write(folder / name.replace("/", "_"), data)
        write(folder / "manifest.json", encode({"previous": self.last.decode() if self.last else None,
              "hashes": {n: digest(d) for n, d in self.before.items()}, "after": self.signature(self.files)}))
        return folder

    def replace(self, files, pointer):
        done = []
        try:
            for name, data in files.items():
                target = self.target(name)
                if read(target) != self.before[name]:
                    raise ValueError("Cambio simultáneo en Pi")
                if data != self.before[name]:
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    write(target, data)
                    done.append(name)
            write(self.pointer, pointer)
        except BaseException:
            for name in reversed(done):
                write(self.target(name), self.before[name])
            raise

    def apply(self):
        if self.conflicts:
            raise ValueError("Personalizaciones de Pi sin reconciliar")
        if self.changed:
            folder = self.snapshot()
            self.replace(self.files, folder.name.encode())

    def rollback(self):
        if not self.folder or self.conflicts:
            raise ValueError("Sin respaldo aplicable o cambios locales en Pi")
        manifest = load(self.folder / "manifest.json")
        old = {n: read(self.folder / n.replace("/", "_")) for n in self.before if n in manifest["hashes"]}
        if {n: digest(d) for n, d in old.items()} != manifest["hashes"]:
            raise ValueError("Respaldo de Pi incompleto")
        original = json.loads(old[SETTINGS])
        restored = self.merge(projected(original))
        if ([p for p in original["packages"] if not matching(p)] ==
                [p for p in self.settings["packages"] if not matching(p)]):
            restored = encode({**json.loads(restored), "packages": original["packages"]})
        if json.loads(restored) != json.loads(old[SETTINGS]):
            old[SETTINGS] = restored
        prev = manifest["previous"]
        self.replace(old, prev.encode() if prev else None)


def verify(home, config, files):
    """Boot from the package list in a disposable HOME without network access."""
    from pi_experiment import sandbox, run
    with tempfile.TemporaryDirectory(prefix="pi-managed-") as directory:
        temp = Path(directory)
        (temp / "project").mkdir()
        base = temp / "home/.pi/agent"
        settings = json.loads(files[SETTINGS])
        settings["packages"] = [p for p in settings["packages"] if matching(p) or
                                any(registered({"packages": [p]}, n) for n in
                                    ("@coresofthq/pi-litellm-autorouter", "pi-fallback-provider"))]
        safe = {k: settings[k] for k in ("packages", "subagents", "defaultModel", "defaultProvider")}
        for name, data in {**files, SETTINGS: encode(safe)}.items():
            target = (base.parent if name == "fallback-chains.json" else base) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (base / "npm").mkdir()
        box = sandbox(home, temp)
        box[-1:-1] = ["--ro-bind", home / ".pi/agent/npm/node_modules",
                       "/lab/home/.pi/agent/npm/node_modules"]
        result = run(box + ["/opt/pi/node_modules/.bin/pi", "--offline", "--mode", "rpc",
                            "--no-session", "-ns", "-np", "-nc", "--no-themes", "-e", "/probe.mjs"])
        if (result["selected"] != "autorouter/tiered" or not {"subagent", "bg_wait"}.issubset(result["active"])
                or result["models"] != ["autorouter/tiered"]):
            raise ValueError("Registro incompleto de Pi")
        box[-1:-1] = ["--ro-bind", ROOT / "scripts/pi_profiles.mjs", "/profiles.mjs"]
        found = run(box + ["/profiles.mjs"])
        expected = [[name.lower(), "openai-codex/"+spec["model"], spec["effort"],
                     ["read"] if spec["sandbox"] == "read-only" else ["edit","read","write"], True]
                    for name, spec in config["roles"].items()]
        if sorted(found) != sorted(expected):
            raise ValueError("Los perfiles descubiertos no coinciden")
        verify_bridge(temp, base, box, config)
        print("Pi · cuatro perfiles, router y READ aislado verificados")


def verify_bridge(temp, base, box, config):
    """Run the actual installed tool with only the final transport replaced."""
    import subprocess
    from pi_experiment import run
    project = temp / "project"
    policy = config["projectPolicy"]
    allow = temp / "home" / policy["classification"]["publicList"]
    allow.parent.mkdir(parents=True, exist_ok=True)
    allow.write_bytes(encode(["/lab/project"]))
    allow.chmod(0o600)
    (project / "sample.py").write_text("TOTAL = 17\n")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=project, text=True,
                                       env={"HOME": str(temp), "PATH": "/usr/bin"}).strip()
    git("init", "-q")
    git("add", "sample.py")
    git("update-ref", policy["classification"]["publicRef"], git("write-tree"))
    with (base / "config-sync/scripts/public_read.py").open("a") as helper:
        helper.write("""
def invoke(home, request, live):
    assert request['content'] == 'TOTAL = 17\\n'
    assert request['model'].startswith('nvidia/')
    return dict(status='stop', tokens=7, text='SYNTHETIC_OK')
""")
    box[-1:-1] = ["--ro-bind", ROOT / "scripts/bridge_probe.mjs", "/bridge.mjs"]
    if run(box + ["/bridge.mjs"]) != {"bridge": True}:
        raise ValueError("Puente READ incompatible")
