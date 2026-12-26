import runtime_profiles as profiles
import isolation
import codecs
import hashlib
import re
import psutil
import base64
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from collections import deque
from pathlib import Path

DATA = Path(os.getenv("DATA_DIR", "data")).resolve()
LIMIT = 100 * 1024 * 1024
WINDOWS = os.name == "nt"


CODE_EXTENSIONS = set(".py .pyw .pyi .pyx .js .mjs .cjs .ts .jsx .tsx .html .css .scss .sql .sh .ps1 .bat .cmd .c .h .cpp .hpp .rs .go .java .php .rb .lua .jinja .jinja2 .j2 .vue .svelte".split())


def code_file(path):
    return path.suffix.lower() in CODE_EXTENSIONS and "__pycache__" not in path.parts


def editable_bytes(path):
    if not path.is_file() or path.stat().st_size > 1024**2:
        raise ValueError("Only UTF-8 text files up to 1 MiB can be edited")
    with path.open("rb") as stream:
        content = stream.read(1024**2 + 1)
    if b"\0" in content or len(content) > 1024**2:
        raise ValueError("Binary file")
    content.decode("utf8")
    return content


def editable_paths(root):
    for path in root.rglob("*"):
        if not code_file(path) or path.is_symlink() or path.is_junction():
            continue
        try:
            editable_bytes(path)
        except (OSError, ValueError):
            continue
        yield path.relative_to(root).as_posix()


def unpack(files, root):
    total = count = 0

    def save(name, content):
        nonlocal total, count
        parts = name.replace("\\", "/").split("/")
        if any(not p or p in (".", "..") or ":" in p or p.endswith((" ", "."))
               or (WINDOWS and os.path.isreserved(p)) for p in parts):
            raise ValueError("Invalid path")
        if any(p in (".git", ".venv", "__pycache__") for p in parts):
            return
        count += 1
        total += len(content)
        if count > 1000 or total > LIMIT:
            raise ValueError("Maximum 1,000 files and 100 MiB uncompressed")
        dest = root.joinpath(*parts)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as out:
            out.write(content)

    for item in files:
        name = item["name"]
        data = item["data"]
        raw = data if isinstance(data, memoryview) else base64.b64decode(data, validate=True)
        if len(raw) > LIMIT:
            raise ValueError("Maximum 100 MiB per project")
        if len(files) == 1 and name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for info in archive.infolist():
                    if not info.is_dir():
                        if info.file_size > LIMIT - total or info.flag_bits & 1:
                            raise ValueError("ZIP is too large or encrypted")
                        save(info.filename, archive.read(info))
        else:
            save(name, raw)


def create(payload, vault, restore=None):
    name = payload["name"].strip()
    if not 1 <= len(name) <= 70:
        raise ValueError("Enter a name up to 70 characters long")
    folder = DATA / uuid.uuid4().hex
    root = folder / "src"
    folder.mkdir(mode=0o700, parents=True)
    root.mkdir()
    try:
        if restore:
            restore(folder)
        else:
            unpack(payload["files"], root)
        scripts = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py") if p.is_file())
        entry = payload.get("entry", "").strip()
        if not scripts:
            raise ValueError("A .py file is required")
        if not entry and len(scripts) == 1:
            entry = scripts[0]
        if entry not in scripts:
            matches = [s for s in scripts if ("/"+s).endswith("/"+(entry or "main.py"))]
            if len(matches) != 1:
                raise ValueError("Choose an entry point. Available options → " +
                                 ", ".join(scripts[:8]))
            entry = matches[0]
        service = Service(folder, name, entry, vault)
        service.configure(payload)
        return service
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def terminate(proc, force=False):
    if isinstance(proc, isolation.Process):
        proc.stop(force)
        return
    try:
        if WINDOWS:
            proc.kill() if force else proc.terminate()
        else:
            os.killpg(proc.pid, signal.SIGKILL if force else signal.SIGTERM)
    except ProcessLookupError:
        pass


class SystemLine(str):
    """Mark translatable events without modifying output from user programs."""


class Service:
    def __init__(self, folder, name, entry, vault, autostart=False, restart=False, variables=None, runtime=None, sealed_secrets=None):
        self.folder, self.name, self.entry = folder, name, entry
        self.id = folder.name
        self.storage = folder / "storage"
        self.storage.mkdir(exist_ok=True)
        self.runtime = profiles.settings(runtime or {}, {}, self.storage, restoring=True)
        self.vault = vault
        self.autostart, self.restart = autostart, restart
        self.variables = variables or {}
        self.sealed_secrets = sealed_secrets
        self.secret_names = sorted(self.reveal())
        if isolation.BROKER is not None:
            migrating = folder.stat().st_gid == os.getgid()
            if migrating:
                folder.chmod(0o700)
            for name in ("src","storage","home","env"):
                directory = folder / name
                directory.mkdir(exist_ok=True)
                if directory.is_symlink():
                    raise ValueError("Invalid service link")
                directory.chmod(0o770)
                if migrating:
                    for item in directory.rglob("*"):
                        if not item.is_symlink() and item.stat().st_uid == os.getuid():
                            mode = item.stat().st_mode & 0o777
                            item.chmod(mode | ((mode & 0o700) >> 3))
        self.changed = lambda: None
        self.seq = 0
        self.partial = ''
        self.cpu = self.ram = 0
        self.monitor = None
        self.io_lock = threading.Lock()
        self.lock = threading.RLock()
        self.logs = deque(maxlen=500)
        self.state = "stopped"
        self.started = self.proc = self.worker = None
        self.cancel = threading.Event()

    def reveal(self):
        if not self.sealed_secrets:
            return {}
        return self.vault.unseal(self.id + "/secrets", self.sealed_secrets)

    def configure(self, body):
        with self.lock:
            variables = self.variables.copy()
            for key, value in body.get("variables", {}).items():
                if not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", key):
                    raise ValueError("Invalid variable name")
                if value is None:
                    variables.pop(key, None)
                elif isinstance(value, str) and "\0" not in value and len(value) <= 16384:
                    variables[key] = value
                else:
                    raise ValueError("Invalid variable value")
            secrets = self.reveal()
            for name, value in body.get("secrets", {}).items():
                if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}", name):
                    raise ValueError("Invalid secret name")
                if value is None:
                    secrets.pop(name, None)
                elif isinstance(value, str) and 0 < len(value.encode()) <= 65536:
                    secrets[name] = value
                else:
                    raise ValueError("Each secret must contain 1 byte to 64 KiB of text")
            if len(secrets) > 100 or sum(len(v.encode()) for v in secrets.values()) > 1024**2:
                raise ValueError("Maximum 100 secrets and 1 MiB per service")
            sealed = self.vault.seal(self.id + "/secrets", secrets) if secrets else None
            runtime = profiles.settings(body, self.runtime, self.storage)
            data = dict(name=self.name, entry=self.entry, runtime=runtime, sealed_secrets=sealed, sealed=self.vault.seal(self.id, variables),
                        autostart=bool(body.get("autostart", self.autostart)),
                        restart=bool(body.get("restart", self.restart)))
            temp = self.folder / "service.tmp"
            temp.write_text(json.dumps(data))
            temp.chmod(0o600)
            temp.replace(self.folder / "service.json")
            self.runtime = runtime
            self.variables = variables
            self.sealed_secrets = sealed
            self.secret_names = sorted(secrets)
            self.autostart, self.restart = data["autostart"], data["restart"]
            self.changed()

    def files(self, body):
        storage = body.get("area") == "storage"
        root = self.storage if storage else self.folder / "src"
        op = body.get("op", "list")
        with self.io_lock:
            if op != "list":
                parts = body["path"].replace("\\", "/").split("/")
                path = root
                for part in parts:
                    if (not part or part in (".", "..") or ":" in part or part.endswith((" ", "."))
                            or (WINDOWS and os.path.isreserved(part))):
                        raise ValueError("Invalid path")
                    path = path / part
                    if path.is_symlink() or path.is_junction():
                        raise ValueError("Links are not allowed")
                if not path.resolve().is_relative_to(root.resolve()):
                    raise ValueError("Path outside project")
                if not code_file(path):
                    raise ValueError("Only source code files are allowed")
                if op != "create":
                    content = editable_bytes(path)
                if op == "read":
                    return dict(text=content.decode("utf8"), version=hashlib.sha256(content).hexdigest())
                if op == "delete":
                    if not storage and path == root / self.entry:
                        raise ValueError("Cannot delete the entry point")
                    path.unlink()
                elif op in ("create", "write"):
                    raw = body["text"].encode("utf8")
                    if b"\0" in raw:
                        raise ValueError("Binary file")
                    if len(raw) > 1024**2:
                        raise ValueError("Maximum 1 MiB")
                    if op == "create":
                        path.parent.mkdir(exist_ok=True, parents=True)
                        with path.open("xb") as out:
                            out.write(raw)
                    else:
                        if hashlib.sha256(content).hexdigest() != body["version"]:
                            raise ValueError("File changed. Reopen it before saving")
                        temp = path.with_name(uuid.uuid4().hex)
                        temp.write_bytes(raw)
                        temp.replace(path)
                else:
                    raise ValueError("Unknown operation")
            return dict(paths=sorted(editable_paths(root)))

    def sample(self):
        with self.lock:
            if self.monitor:
                try:
                    self.cpu = self.monitor.cpu_percent()
                    self.ram = round(self.monitor.memory_info().rss / 1048576, 1)
                except psutil.Error:
                    self.cpu = self.ram = 0

    def send(self, line):
        with self.lock:
            if self.state != "running" or not self.proc:
                raise ValueError("Service is stopped")
            stream = self.proc.stdin
        if not isinstance(line, str) or len(line) > 4096:
            raise ValueError("Maximum 4,096 characters")
        stream.write((line + "\n").encode())
        stream.flush()

    def info(self):
        with self.lock:
            return dict(id=self.id, name=self.name, entry=self.entry, state=self.state, **self.runtime,
                        autostart=self.autostart, restart=self.restart, variables=sorted(self.variables), secrets=self.secret_names,
                        empty_variables=sorted(k for k, v in self.variables.items() if not v),
                        cpu=self.cpu, ram=self.ram, uptime=int(time.monotonic()-self.started) if self.started else 0)

    def log(self, line, *, system=True):
        with self.lock:
            self.seq += 1
            text = time.strftime("%H:%M:%S ") + line.rstrip("\r\n")
            self.logs.append(SystemLine(text) if system else text)

        self.changed()

    def start(self):
        with self.lock:
            if self.worker:
                raise ValueError("Service is already active")
            self.cancel.clear()
            self.state = "starting"
            self.worker = threading.Thread(target=self.run, daemon=True)
            self.worker.start()
            self.changed()

    def stop(self):
        with self.lock:
            worker = self.worker
            if not worker:
                return
            self.state = "stopping"
            self.cancel.set()
            self.changed()
            if self.proc:
                terminate(self.proc)
        worker.join(4)
        if worker.is_alive():
            with self.lock:
                if self.proc:
                    terminate(self.proc, True)
            worker.join(2)
        if worker.is_alive():
            raise ValueError("Service is still stopping")

    def execute(self, args, cwd, running=False, extra=None):
        with self.lock:
            if self.cancel.is_set():
                return -1
            env = {**os.environ, **(self.variables if running else {}), **(extra or {}),
                   "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
            env.pop("PYTHONPATH", None)
            env.pop("PYTHONHOME", None)
            for name in ("VAULT_DIR", "PYFLEET_DOMAIN", "PYFLEET_LAN_IPS"):
                env.pop(name, None)
            proc = self.proc = isolation.start(self, args, cwd, env, self.reveal() if running else {}, running)
            if running:
                try:
                    self.monitor = psutil.Process(proc.pid)
                    self.monitor.cpu_percent()
                except psutil.Error:
                    self.monitor = None
                self.started = time.monotonic()
                self.state = "running"
                self.changed()

        def drain():
            with proc.stdout:
                decoder = codecs.getincrementaldecoder("utf8")("replace")
                pending = ""
                while chunk := proc.stdout.read1(4096):
                    pending += decoder.decode(chunk)
                    lines = pending.split("\n")
                    pending = lines.pop()
                    if len(pending) > 4096:
                        lines.append(pending)
                        pending = ""
                    with self.lock:
                        self.partial = pending
                        for line in lines:
                            self.log(line, system=False)
                    self.changed()
                with self.lock:
                    self.partial = ""
                    if pending:
                        self.log(pending, system=False)

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        code = proc.wait()
        if proc.stdin:
            proc.stdin.close()
        if not WINDOWS and not isinstance(proc, isolation.Process):
            terminate(proc, True)
        reader.join(1)
        with self.lock:
            self.proc = self.monitor = None
            self.cpu = self.ram = 0
        return code

    def run(self):
        delay = 1
        while True:
            began = time.monotonic()
            code = self.attempt()
            with self.lock:
                self.started = None
                if not code or self.cancel.is_set() or not self.restart:
                    break
                if time.monotonic() - began > 60:
                    delay = 1
                self.state = "retrying"
                self.log(f"Exit code {code}. Retrying in {delay} s")
            if self.cancel.wait(delay):
                break
            delay = min(60, delay * 2)
            with self.lock:
                if not self.restart or self.cancel.is_set():
                    break
                self.state = "starting"
                self.changed()
        with self.lock:
            stopped = self.cancel.is_set()
            self.state = "stopped" if stopped or not code else "failed"
            self.worker = None
            self.log("Service stopped" if stopped else f"Process exited with code {code}")

    def attempt(self):
        code = 1
        try:
            if self.secret_names and isolation.BROKER is None:
                raise RuntimeError("Linux isolation is required for /run/secrets")
            root = self.folder / "src"
            script = root / self.entry
            env = self.folder / "env"
            python = env / ("Scripts/python.exe" if WINDOWS else "bin/python")
            req = next((p / "requirements.txt" for p in script.parents
                        if p.is_relative_to(root) and (p / "requirements.txt").is_file()), None)
            with self.lock:
                config = self.runtime.copy()
            version = config["version"]
            if version not in profiles.PYTHONS:
                raise ValueError(f"Python {version} is unavailable. Check Settings.")
            interpreter = profiles.PYTHONS[version]
            packages = profiles.dependencies(config)
            profile = config["profile"]
            extra = {"PYFLEET_DATA_DIR": str(self.storage), "DATA_DIR": str(self.storage),
                     "VIRTUAL_ENV": str(env), "PATH": str(python.parent) + os.pathsep + os.environ["PATH"]}
            if profile == "playwright":
                extra["PLAYWRIGHT_BROWSERS_PATH"] = str(env / "browsers")
            if profile == "selenium":
                extra["SE_CHROMEDRIVER"] = shutil.which("chromedriver")
                extra["SE_BROWSER_PATH"] = shutil.which("chromium")
            inputs = [interpreter, version, profile, packages, str(req), sys.platform,
                      os.getenv("PYFLEET_RUNTIME", "local")]
            signature = hashlib.sha256(json.dumps(inputs).encode() + (req.read_bytes() if req else b"")).hexdigest()
            ready = env / ".ready"
            if not python.exists() or not ready.exists() or ready.read_text() != signature:
                self.log(f"Preparing Python {version} · {profiles.PROFILES[profile]}")
                args = [interpreter, "-m", "venv", "--clear", str(env)]
                if not req and not packages:
                    args.append("--without-pip")
                if self.execute(args, self.folder):
                    return 1
                if req or packages:
                    self.log("Installing dependencies…")
                    install = [str(python), "-m", "pip", "install", "--no-input", "--disable-pip-version-check"]
                    if req:
                        install.extend(["-r", "requirements.txt"])
                    if self.execute(install + packages, req.parent if req else root, extra=extra):
                        return 1
                if profile == "playwright":
                    self.log("Installing Chromium for the project’s Playwright version…")
                    if self.execute([str(python), "-m", "playwright", "install", "chromium"],
                                    self.folder, extra=extra):
                        return 1
                ready.write_text(signature)
            argv = profiles.arguments(config["args"], self.storage)
            self.log("Running " + self.entry)
            code = self.execute([str(python), "-u", str(script), *argv], script.parent, True, extra)
        except Exception as exc:
            self.log(str(exc))
        return code
