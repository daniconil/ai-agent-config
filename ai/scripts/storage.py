"""One private directory for role templates. Never import arbitrary HOME files."""
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def read(path):
    if path.is_symlink():
        raise ValueError("Enlace simbólico bloqueado")
    if not path.exists():
        return None
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError("Destino no seguro")
    return path.read_bytes()


def write(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


class Store:
    def __init__(self, home, files):
        self.base = home / ".config/config-sync/roles"
        self.state = home / ".local/state/config-sync"
        for path in (self.base, self.state):
            if path.resolve() != path:
                raise ValueError("Directorio enlazado, aplicación bloqueada")
        self.files = files
        self.manifest = self.state / "managed.json"
        self.before = {name: read(self.base / name) for name in files}
        self.previous = read(self.manifest)
        self.known = json.loads(self.previous or b"{}")
        self.changed = [n for n in files if self.before[n] != files[n]]
        self.conflicts = [n for n in files if digest(self.before[n]) != self.known.get(n)]
        self.changed.extend(n for n in self.conflicts if n not in self.changed)

    def prepare(self):
        for directory in (self.state, self.base):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            if directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
                raise ValueError("Directorio de gestión sin permisos privados")

    def snapshot(self):
        self.prepare()
        folder = Path(tempfile.mkdtemp(prefix="backup-", dir=self.state))
        for name, data in self.before.items():
            write(folder / name, data)
        write(folder / "managed.json", self.previous)
        return folder

    def replace(self, files, manifest):
        done = []
        try:
            for name, data in files.items():
                path = self.base / name
                if read(path) != self.before[name]:
                    raise ValueError("El destino cambió durante la operación")
                if data != self.before[name]:
                    write(path, data)
                    done.append(name)
            write(self.manifest, manifest)
        except BaseException:
            for name in reversed(done):
                write(self.base / name, self.before[name])
            raise

    def apply(self):
        if self.conflicts:
            raise ValueError("Hay personalizaciones locales, aplicación bloqueada")
        if not self.changed:
            return
        backup = self.snapshot()
        hashes = {name: digest(data) for name, data in self.files.items()}
        hashes["backup"] = backup.name
        self.replace(self.files, json.dumps(hashes).encode())

    def rollback(self):
        name = self.known.get("backup", "")
        if not name.startswith("backup-") or "/" in name:
            raise ValueError("Sin aplicación que restaurar")
        if any(digest(data) != self.known.get(n) for n, data in self.before.items()):
            raise ValueError("Cambios posteriores a la aplicación, restauración bloqueada")
        folder = self.state / name
        if not folder.is_dir() or folder.is_symlink():
            raise ValueError("Respaldo ausente")
        prior = read(folder / "managed.json")
        hashes = json.loads(prior or b"{}")
        previous = {n: read(folder / n) for n in self.files}
        if any(digest(data) != hashes.get(n) for n, data in previous.items()):
            raise ValueError("Respaldo incompleto")
        self.prepare()
        self.replace(previous, prior)
