"""IPC with the Linux launch broker. Only the panel inherits the control socket."""
import json
import os
import socket
import subprocess

BROKER = None
if os.getenv("PYFLEET_BROKER_FD"):
    BROKER = socket.socket(fileno=int(os.environ.pop("PYFLEET_BROKER_FD")))
    BROKER.set_inheritable(False)


class Process:
    def __init__(self, service, args, cwd, env, secrets, interactive):
        client, remote = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.channel = client
        r, w = os.pipe()
        out, writer = os.pipe()
        self.stdout = os.fdopen(out, "rb")
        self.stdin = os.fdopen(w, "wb")
        if not interactive:
            self.stdin.close()
        with remote, os.fdopen(r, "rb") as source, os.fdopen(writer, "wb") as sink, \
                os.fdopen(os.memfd_create("job"), "w+b") as spec:
            spec.write(json.dumps([args, str(cwd), env, secrets]).encode())
            spec.seek(0)
            socket.send_fds(BROKER, [service.id.encode()], [remote.fileno(), source.fileno(),
                                                           sink.fileno(), spec.fileno()])
        reply = client.recv(100)
        if not reply.isdigit():
            self.stdout.close()
            self.stdin.close()
            client.close()
            raise RuntimeError("Could not prepare service isolation")
        self.pid = int(reply)

    def stop(self, force):
        try:
            self.channel.send(b"K" if force else b"T")
        except OSError:
            pass

    def wait(self):
        with self.channel:
            return int(self.channel.recv(100) or b"1")


def start(service, args, cwd, env, secrets, interactive):
    if BROKER is not None:
        return Process(service, args, cwd, env, secrets, interactive)
    if secrets:
        raise RuntimeError("This server requires Linux isolation to use /run/secrets")
    return subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE if interactive else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=os.name != "nt", env=env)
