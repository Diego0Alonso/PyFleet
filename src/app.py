import asyncio
import ipaddress
import ssl
import socket
import secrets
import time
from collections import deque

import json
import os
import signal
import sys
import threading
import zipfile
from pathlib import Path

from tornado import httpserver, ioloop, iostream, web, websocket

import manager
import migration
import lan_https
from security import Vault, VAULT, provision

WEB = Path(__file__).parent / "web"
services = {}


SESSION_SECONDS = 8 * 3600


def origin(request, domain, lan=()):
    if lan:
        if request.host not in lan:
            return None
        client = ipaddress.ip_address(request.remote_ip)
        if not any(client in network for network in lan.values()):
            return None
        return "https://" + request.host
    if domain:
        return "https://" + domain if request.host.lower() == domain else None
    if request.host_name in ("127.0.0.1", "localhost"):
        return "http://" + request.host
    return None


class RedirectOnly(web.RequestHandler):
    """Plain HTTP has no routes into the panel or its authentication logic."""

    def prepare(self):
        target = origin(self.request, "", self.settings["lan"])
        uri = self.request.uri
        self.set_header("Cache-Control", "no-store")
        if not target:
            self.set_status(403)
        elif self.request.method not in ("GET", "HEAD") or self.request.headers.get("Upgrade"):
            self.set_status(400)
        elif not uri.startswith("/") or uri.startswith("//") or "\\" in uri:
            self.set_status(400)
        else:
            self.set_status(307)
            self.set_header("Location", target + uri)
        self.finish()


class LanServer(httpserver.HTTPServer):
    def initialize(self, fleet, tls, **options):
        super().initialize(fleet, **options)
        self.tls = tls
        redirect = web.Application([(r"/.*", RedirectOnly)], lan=fleet.lan,
                                   log_function=lambda handler: None)
        self.plain = httpserver.HTTPServer(
            redirect, no_keep_alive=True, max_body_size=0, max_header_size=16384,
            idle_connection_timeout=5, body_timeout=5,
        )

    async def handle_stream(self, stream, address):
        # Peek without consuming the TLS ClientHello or buffering it in Tornado.
        loop = ioloop.IOLoop.current()
        ready = asyncio.Event()
        sock = stream.socket
        try:
            async with asyncio.timeout(10):
                loop.add_handler(sock, lambda *_: ready.set(), loop.READ)
                try:
                    await ready.wait()
                    first = sock.recv(1, socket.MSG_PEEK)
                finally:
                    loop.remove_handler(sock)
                if first == b"\x16":
                    secure = await stream.start_tls(server_side=True, ssl_options=self.tls)
                    super().handle_stream(secure, address)
                elif first.isupper():
                    self.plain.handle_stream(stream, address)
                else:
                    stream.close()
        except (OSError, iostream.StreamClosedError):
            # start_tls transfers ownership of the socket to the SSL stream.
            if stream.socket is not None:
                stream.close()


class Handler(web.RequestHandler):
    def set_default_headers(self):
        self.set_header("Cache-Control", "no-store")
        self.set_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")

    def prepare(self):
        fleet = self.application
        if self.request.method == "GET" and self.request.path == "/healthz":
            self.finish(dict(status="ready" if fleet.vault else "setup"))
            return
        expected = origin(self.request, fleet.domain, fleet.lan)
        if not expected or self.request.headers.get("Origin", expected) != expected:
            raise web.HTTPError(403)
        self.token = self.get_cookie(fleet.cookie)
        public = self.request.path in ("/", "/login.js", "/i18n.js", "/app.js", "/style.css")
        if self.request.method == "GET" and public:
            return
        if self.request.headers.get("X-PyFleet") != "1":
            raise web.HTTPError(403)
        if self.request.path == "/register":
            if fleet.vault:
                self.set_status(409)
                self.finish(dict(error="An administrator account already exists."))
            return
        if not fleet.vault:
            self.set_status(503)
            self.finish(dict(error="Create the administrator account first."))
            return
        if self.request.path != "/login" and not fleet.valid(self.token):
            self.set_status(401)
            self.finish(dict(error="Sign in to continue."))

    def allow_attempt(self):
        fleet = self.application
        if len(self.request.body) > 8192:
            raise web.HTTPError(413)
        ip = self.request.headers.get("X-Real-IP") if fleet.domain else self.request.remote_ip
        now = time.monotonic()
        while fleet.attempts and fleet.attempts[0][0] <= now - 60:
            fleet.attempts.popleft()
        if len(fleet.attempts) >= 60 or sum(addr == ip for _, addr in fleet.attempts) >= 6:
            self.set_status(429)
            self.finish(dict(error="Too many attempts. Wait one minute."))
            return False
        fleet.attempts.append((now, ip))
        return True

    async def login(self, body):
        fleet = self.application
        if not self.allow_attempt():
            return
        if self.request.path == "/register":
            async with fleet.registration:
                if fleet.vault or fleet.account_path.exists() or any(manager.DATA.glob("*/service.json")):
                    self.set_status(409)
                    return self.finish(dict(error="An account or data already exists. Check the key volume."))
                if body.get("password") != body.get("confirm"):
                    raise ValueError("Passwords do not match.")
                await asyncio.to_thread(provision, body["username"], body["password"],
                                        fleet.account_path, fleet.minimum, True)
                fleet.vault = Vault(fleet.account_path)
                ok = True
        else:
            async with fleet.verifying:
                ok = await asyncio.to_thread(fleet.vault.verify, body.get("username"), body.get("password"))
        if not ok:
            self.set_status(401)
            return self.finish(dict(error="Incorrect username or password."))
        fleet.sessions.pop(self.token, None)
        token = secrets.token_urlsafe(32)
        fleet.sessions[token] = time.monotonic() + SESSION_SECONDS
        self.set_cookie(fleet.cookie, token, httponly=True, secure=bool(fleet.domain or fleet.lan),
                        samesite="Strict", max_age=SESSION_SECONDS, path="/")
        self.finish(dict(ok=True))

    def get(self, path):
        if path == "session":
            return self.finish(dict(ok=True))
        if path == "services":
            return self.finish(self.application.snapshot())
        if path.startswith("logs/") and (s := services.get(path[5:])):
            with s.lock:
                return self.finish(json.dumps(list(s.logs)))
        if path == "" and not self.application.valid(self.token):
            self.set_header("Content-Type", "text/html; charset=utf-8")
            html = (WEB / "login.html").read_text(encoding="utf8")
            mode = "login" if self.application.vault else "register"
            return self.finish(html.replace("{{mode}}", mode).replace("{{minimum}}", str(self.application.minimum)))
        types = {"i18n.js": "text/javascript", "login.js": "text/javascript", "": "text/html", "app.js": "text/javascript", "style.css": "text/css"}
        if path not in types:
            raise web.HTTPError(404)
        self.set_header("Content-Type", types[path] + "; charset=utf-8")
        self.finish((WEB / (path or "index.html")).read_bytes())

    async def post(self, path):
        try:
            if path in ("services", "restore") and self.request.headers.get("Content-Type") == "application/octet-stream":
                raw = memoryview(self.request.body)
                offset = 4 + int.from_bytes(raw[:4], "big")
                if not 4 < offset <= min(len(raw), 4 * 1024**2) or len(raw)-offset > manager.LIMIT + (64 if path == "restore" else 0):
                    raise ValueError("Invalid upload or size over 100 MiB")
                body = json.loads(bytes(raw[4:offset]))
                if not 1 <= len(body["files"]) <= 1000:
                    raise ValueError("Maximum 1,000 files")
                for item in body["files"]:
                    size = item["size"]
                    if not isinstance(size, int) or size < 0 or offset + size > len(raw):
                        raise ValueError("Incorrect file size")
                    item["data"] = raw[offset:offset+size]
                    offset += size
                if offset != len(raw):
                    raise ValueError("Incomplete upload")
            else:
                body = json.loads(self.request.body or b"{}")
            if path in ("login", "register"):
                await self.login(body)
                return
            if path == "logout":
                self.application.sessions.pop(self.token, None)
                self.clear_cookie(self.application.cookie, path="/", secure=bool(self.application.domain or self.application.lan))
                self.application.broadcast()
                return self.finish(dict(ok=True))
            if path == "restore":
                async with self.application.verifying:
                    service = await asyncio.to_thread(migration.restore_service, body["files"][0]["data"],
                                                      body["password"], self.application.vault)
                self.application.register(service)
            elif path == "services":
                service = await asyncio.to_thread(manager.create, body, self.application.vault)
                self.application.register(service)
                if body.get("start"):
                    service.start()
            else:
                key, action = path.split("/")
                service = services[key]
                if action == "export":
                    if not self.allow_attempt():
                        return
                    vault = self.application.vault
                    async with self.application.verifying:
                        if not await asyncio.to_thread(vault.verify, vault.account["username"], body["admin"]):
                            raise ValueError("Incorrect administrator password")
                        data = await asyncio.to_thread(migration.export_service, service, body["password"])
                    self.set_header("Content-Type", "application/octet-stream")
                    self.set_header("Content-Disposition", 'attachment; filename="service.pyfleet"')
                    return self.finish(data)
                if action == "files":
                    return self.finish(await asyncio.to_thread(service.files, body))
                if action == "settings":
                    await asyncio.to_thread(service.configure, body)
                elif action in ("start", "stop", "restart"):
                    if action != "start":
                        await asyncio.to_thread(service.stop)
                    if action != "stop":
                        service.start()
                else:
                    raise web.HTTPError(404)
            self.finish(service.info())
        except ValueError as exc:
            self.set_status(400)
            self.finish(dict(error=str(exc)))
        except (KeyError, AttributeError, TypeError, OSError, zipfile.BadZipFile, RuntimeError):
            self.set_status(400)
            self.finish(dict(error="Check the paths, format and whether the file already exists."))


class Live(websocket.WebSocketHandler):
    selected = None
    cursor = 0
    sending = False
    pending = False

    def prepare(self):
        expected = origin(self.request, self.application.domain, self.application.lan)
        if not expected or self.request.headers.get("Origin") != expected:
            raise web.HTTPError(403)
        self.token = self.get_cookie(self.application.cookie)
        if not self.application.valid(self.token):
            raise web.HTTPError(401)

    def open(self):
        self.set_nodelay(True)
        self.application.clients.add(self)
        self.push()

    def on_close(self):
        self.application.clients.discard(self)

    async def on_message(self, raw):
        if not self.application.valid(self.token):
            self.close(4001)
            return
        try:
            data = json.loads(raw)
            service = services[data["id"]]
            if data["type"] == "watch":
                self.selected = service
                self.cursor = 0
                self.push()
            elif data["type"] == "stdin" and self.selected is service:
                await asyncio.to_thread(service.send, data["line"])
        except (OSError, KeyError, ValueError, TypeError):
            if self.ws_connection:
                self.write_message(dict(error="Could not send input. Check the service."))

    def push(self):
        if not self.application.valid(self.token):
            self.close(4001)
            return
        if self.sending:
            self.pending = True
            return
        self.sending = True
        asyncio.create_task(self.flush_updates())

    async def flush_updates(self):
        try:
            while self.ws_connection:
                self.pending = False
                packet = self.application.snapshot()
                s = self.selected
                if s:
                    with s.lock:
                        delta = s.seq - self.cursor
                        packet.update(id=s.id, partial=s.partial, reset=not self.cursor or delta > len(s.logs),
                                      lines=list(s.logs)[-delta:] if delta else [])
                        packet["system"] = [i for i, line in enumerate(packet["lines"])
                                            if isinstance(line, manager.SystemLine)]
                        self.cursor = s.seq
                await self.write_message(packet)
                if not self.pending:
                    break
        except websocket.WebSocketClosedError:
            pass
        finally:
            self.sending = False


class Fleet(web.Application):
    def __init__(self, vault, domain="", lan=None, account_path=VAULT):
        self.account_path = account_path
        self.registration = asyncio.Lock()
        self.lan = lan or {}
        self.minimum = 15 if domain else 8
        self.vault = vault
        self.domain = domain.lower()
        self.cookie = "__Host-pyfleet" if self.domain or self.lan else "pyfleet"
        self.sessions = {}
        self.verifying = asyncio.Semaphore(2)
        self.attempts = deque()
        super().__init__([(r"/ws", Live), (r"/(.*)", Handler)],
                         websocket_ping_interval=20, websocket_max_message_size=65536)
        self.clients = set()
        self.loop = asyncio.get_running_loop()
        self.queued = threading.Event()
        self.timer = ioloop.PeriodicCallback(self.measure, 1000)
        self.timer.start()

    def valid(self, token):
        return self.sessions.get(token, 0) > time.monotonic()

    def register(self, service):
        services[service.id] = service
        service.changed = self.notify
        self.notify()

    def notify(self):
        if not self.queued.is_set():
            self.queued.set()
            self.loop.call_soon_threadsafe(self.broadcast)

    def broadcast(self):
        self.queued.clear()
        for client in tuple(self.clients):
            client.push()

    def snapshot(self):
        return dict(python=sys.version.split()[0], options=manager.profiles.options(), services=[s.info() for s in services.values()])

    def measure(self):
        for token in list(self.sessions):
            if not self.valid(token):
                del self.sessions[token]
        for service in services.values():
            service.sample()
        self.broadcast()

    def restore(self):
        for path in sorted(manager.DATA.glob("*/service.json"), key=lambda p: p.stat().st_mtime):
            data = json.loads(path.read_text())
            legacy = "sealed" not in data
            if not legacy:
                data["variables"] = self.vault.unseal(path.parent.name, data.pop("sealed"))
            service = manager.Service(path.parent, vault=self.vault, **data)
            if legacy:
                service.configure({})
            self.register(service)
        for service in services.values():
            if service.autostart:
                service.start()


async def main():
    port = int(os.getenv("PORT", 8080))
    domain = os.getenv("PYFLEET_DOMAIN", "")
    hosts = os.getenv("PYFLEET_LAN_IPS", "")
    lan = {}
    tls = None
    if hosts:
        if domain:
            raise ValueError("Choose LAN access or an HTTPS proxy")
        if hosts == "auto":
            hosts = await lan_https.address()
            cert, key = lan_https.certificate(VAULT.parent, hosts)
        else:
            cert, key = VAULT.parent / "lan.crt", VAULT.parent / "lan.key"
        for host in hosts.split(","):
            ip = ipaddress.IPv4Address(host.strip())
            if not ip.is_private:
                raise ValueError("A private address is required")
            lan[f"{ip}:{port}"] = ipaddress.ip_network(f"{ip}/24", strict=False)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
    fleet = Fleet(Vault() if VAULT.exists() else None, domain, lan)
    limits = dict(max_body_size=manager.LIMIT + 4 * 1024**2, max_buffer_size=manager.LIMIT + 5 * 1024**2)
    server = LanServer(fleet, tls, **limits) if tls else httpserver.HTTPServer(fleet, **limits)
    server.listen(port, os.getenv("BIND", "127.0.0.1"))
    done = asyncio.Event()
    signal.signal(signal.SIGTERM, lambda *_: fleet.loop.call_soon_threadsafe(done.set))
    address = fleet.domain or next(iter(lan), "")
    print("PyFleet at", "https://" + address if address else f"http://127.0.0.1:{port}", flush=True)
    try:
        if fleet.vault:
            fleet.restore()
        await done.wait()
    finally:
        server.stop()
        fleet.timer.stop()
        await asyncio.gather(*(asyncio.to_thread(s.stop) for s in services.values()))


if __name__ == "__main__":
    asyncio.run(main())
