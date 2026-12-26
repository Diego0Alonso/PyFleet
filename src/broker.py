"""Linux LXC entrypoint. This process has no network listener and never imports bot code."""
import json
import os
import re
import select
import shutil
import tempfile
import signal
import socket
import subprocess
import sys
from pathlib import Path

FLEET = 10001
ROOT = Path("/data")
SECRET_DIR = Path("/run/secrets")


DOCKER = "--docker" in sys.argv[1:]
SECRET_FD = 198


def in_lxc():
    return os.environ.get("container") == "lxc" or Path("/dev/.lxc-boot-id").is_file()


def ensure_shared_memory(lxc):
    # Only accept a memory-backed filesystem. Never write secrets to rootfs.
    def mounted():
        return any(row.split()[4] == "/dev/shm" and " - tmpfs " in row
                   for row in Path("/proc/self/mountinfo").read_text().splitlines())

    if mounted():
        return
    if lxc:
        shm = Path("/dev/shm")
        shm.mkdir(exist_ok=True)
        if shm.is_symlink() or shm.is_mount() or any(shm.iterdir()):
            raise RuntimeError("Expected an empty /dev/shm mount point")
        subprocess.run(["/usr/bin/mount", "-t", "tmpfs", "-o",
                        "size=128m,mode=1777,nosuid,nodev,noexec", "tmpfs", "/dev/shm"],
                       check=False)
        if mounted():
            return
    raise RuntimeError("Missing tmpfs on /dev/shm. Import compose.proxmenux.yaml or configure shared memory.")


def docker_secrets():
    link = f"/proc/self/fd/{SECRET_FD}"
    if SECRET_DIR.is_symlink():
        if os.readlink(SECRET_DIR) != link:
            raise RuntimeError("Unexpected /run/secrets link")
    else:
        SECRET_DIR.symlink_to(link, target_is_directory=True)


def identity(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Invalid service id")
    # The private group on each service directory persists across restarts.
    fd = os.open(ROOT/key, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != FLEET:
            raise PermissionError("Invalid owner")
        uid = info.st_gid
        if uid == FLEET:
            used = {p.lstat().st_gid for p in ROOT.iterdir()}
            uid = next(i for i in range(20000, 60000) if i not in used)
            os.fchown(fd, FLEET, uid)
        if not 20000 <= uid < 60000:
            raise ValueError("Invalid group")
        os.fchmod(fd, 0o710)
        return uid
    finally:
        os.close(fd)


def launch(key, uid, source, sink, spec, directory):
    os.setsid()
    os.dup2(source, 0)
    os.dup2(sink, 1)
    os.dup2(sink, 2)
    with os.fdopen(spec, "rb") as data:
        args, cwd, env, secrets = json.load(data)
    os.closerange(3, 1048576)
    if DOCKER:
        # Resolve /run/secrets relative to the calling process, even after chdir.
        os.chown(directory, 0, uid)
        os.chmod(directory, 0o750)
        fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
        os.dup2(fd, SECRET_FD, inheritable=True)
        os.close(fd)
    else:
        os.unshare(os.CLONE_NEWNS)
        subprocess.run(["/usr/bin/mount", "--make-rprivate", "/"], check=True)
        subprocess.run(["/usr/bin/mount", "-t", "tmpfs", "-o",
                        f"size=4m,mode=0750,gid={uid},nosuid,nodev,noexec", "tmpfs", "/run/secrets"], check=True)
    for name, value in secrets.items():
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}", name):
            raise ValueError("Invalid secret name")
        with (directory/name).open("xb") as file:
            file.write(value.encode("utf8"))
            os.fchown(file.fileno(), 0, uid)
            os.fchmod(file.fileno(), 0o440)
    os.setgroups([uid])
    os.setgid(FLEET)
    os.setuid(uid)
    os.umask(0o007)
    os.chdir(cwd)
    env.update(HOME=str(ROOT/key/"home"), USER=f"bot{uid}", LOGNAME=f"bot{uid}")
    os.execve(args[0], args, env)


def terminate(pid, sig):
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass


def reap_uid(uid):
    # Include grandchildren that created their own session.
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                if entry.stat().st_uid == uid:
                    os.kill(int(entry.name), signal.SIGKILL)
            except ProcessLookupError:
                pass
            except FileNotFoundError:
                pass


def main():
    os.umask(0o077)
    lxc = in_lxc()
    if DOCKER:
        ensure_shared_memory(lxc)
        if lxc and not os.getenv("PYFLEET_DOMAIN"):
            os.environ.setdefault("PYFLEET_LAN_IPS", "auto")
    # New LXC volumes can mask the ownership from the image. Never recurse
    # into project directories: their group IDs isolate individual services.
    for path, mode in ((ROOT, 0o710), (Path("/vault"), 0o700)):
        fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if os.getenv("PYFLEET_LAN_IPS") == "auto":
                os.fchown(fd, FLEET, FLEET)
            os.fchmod(fd, mode)
        finally:
            os.close(fd)
    if DOCKER:
        docker_secrets()
    else:
        SECRET_DIR.mkdir(mode=0o700, exist_ok=True)
        if SECRET_DIR.is_symlink() or any(SECRET_DIR.iterdir()):
            raise RuntimeError("Expected empty /run/secrets")
    control, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    panel = subprocess.Popen([sys.executable, "/app/app.py"], user=FLEET, group=FLEET, extra_groups=[],
                             umask=0o007, pass_fds=(child.fileno(),),
                             env={**os.environ, "PYFLEET_BROKER_FD":str(child.fileno())})
    child.close()
    signal.signal(signal.SIGTERM, lambda *_: panel.terminate())
    jobs = {}
    try:
        while panel.poll() is None:
            ready, _, _ = select.select([control, *jobs], [], [], .08)
            if control in ready:
                key, fds, _, _ = socket.recv_fds(control, 64, 4)
                if not key:
                    break
                if len(fds) != 4:
                    for fd in fds:
                        os.close(fd)
                    continue
                chan = socket.socket(fileno=fds[0])
                try:
                    uid = identity(key.decode())
                    if any(user == uid for _, user, _ in jobs.values()):
                        raise ValueError("Busy")
                    directory = Path(tempfile.mkdtemp(dir="/dev/shm", prefix="pyfleet-")) if DOCKER else SECRET_DIR
                    try:
                        pid = os.fork()
                    except OSError:
                        if DOCKER:
                            directory.rmdir()
                        raise
                    if pid == 0:
                        try:
                            signal.signal(signal.SIGTERM, signal.SIG_DFL)
                            launch(key.decode(), uid, *fds[1:], directory)
                        except BaseException as exc:
                            print("Could not start isolated process:", type(exc).__name__, getattr(exc,"errno",None), file=sys.stderr, flush=True)
                        os._exit(1)
                    jobs[chan] = (pid,uid,directory)
                    chan.send(str(pid).encode())
                except (ValueError,OSError,StopIteration):
                    chan.close()
                finally:
                    for fd in fds[1:]:
                        os.close(fd)
            for chan,(pid,uid,directory) in list(jobs.items()):
                if chan in ready:
                    terminate(pid,signal.SIGTERM if chan.recv(1)==b"T" else signal.SIGKILL)
                finished, status = os.waitpid(pid,os.WNOHANG)
                if finished:
                    reap_uid(uid)
                    if DOCKER:
                        shutil.rmtree(directory)
                    try:
                        chan.send(str(os.waitstatus_to_exitcode(status)).encode())
                    except OSError:
                        pass
                    chan.close()
                    del jobs[chan]
    finally:
        for pid,uid,directory in jobs.values():
            terminate(pid,signal.SIGKILL)
            reap_uid(uid)
            if DOCKER:
                shutil.rmtree(directory)
    return panel.wait()


if __name__ == "__main__":
    sys.exit(main())
