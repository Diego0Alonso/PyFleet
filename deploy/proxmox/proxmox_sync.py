"""Synchronize PyFleet cards from the Proxmox node. Python stdlib only."""
import argparse
import html
import ipaddress
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

BASE = Path(__file__).resolve().parent
BEGIN = "<!-- pyfleet:begin -->"
END = "<!-- pyfleet:end -->"
PROC = Path("/proc")


def command(*args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=30, check=True)
    return p.stdout.strip()


def candidate_parents():
    # Match only the broker and its direct panel child. Never read environments.
    for path in PROC.iterdir():
        if not path.name.isdecimal():
            continue
        try:
            if not (path/"comm").read_text().startswith("python"):
                continue
            if (path/"cmdline").read_bytes().split(b"\0")[1:2] != [b"/app/app.py"]:
                continue
            broker = parent(int(path.name))
            if b"/app/broker.py" in (PROC/str(broker)/"cmdline").read_bytes().split(b"\0"):
                yield broker
        except (OSError, UnicodeError, ValueError):
            continue


def parent(pid):
    return int((PROC/str(pid)/"stat").read_bytes().rsplit(b") ", 1)[1].split()[1])


def locate(pid, containers):
    # Nested Docker processes have their own PID namespace inside the LXC.
    namespace = (PROC/str(pid)/"ns/pid").stat().st_ino
    for _ in range(64):
        if pid in containers:
            nested = namespace != (PROC/str(pid)/"ns/pid").stat().st_ino
            return containers[pid], pid, "docker" if nested else "oci"
        if pid <= 1:
            break
        pid = parent(pid)


def discover():
    brokers = list(candidate_parents())
    if not brokers:
        return
    containers = {}
    for conf in Path("/etc/pve/local/lxc").glob("*.conf"):
        if not conf.stem.isdecimal():
            continue
        try:
            pid = int(command("lxc-info", "-n", conf.stem, "-pH"))
            if pid > 1:
                containers[pid] = conf.stem
        except (ValueError, subprocess.CalledProcessError):
            continue
    for pid in brokers:
        try:
            result = locate(pid, containers)
        except (OSError, ValueError):
            continue
        if result:
            yield result


def address(net, interfaces):
    settings = dict(p.split("=", 1) for p in net.split(",") if "=" in p)
    name = settings.get("name", "eth0")
    configured = settings.get("ip", "dhcp").split("/")[0]
    for dev in interfaces:
        if dev["ifname"] != name:
            continue
        for item in dev.get("addr_info", []):
            if item.get("scope") != "global" or item.get("family") != "inet":
                continue
            ip = ipaddress.IPv4Address(item["local"])
            if configured not in ("dhcp", "manual", str(ip)):
                continue
            if not ip.is_loopback and not ip.is_link_local and not ip.is_unspecified and not ip.is_multicast:
                return str(ip)


def render(ct, mode, ip):
    name = "proxmox-notes.html"
    template = (BASE/name).read_text(encoding="utf8").strip()
    values = dict(ID=ct, URL=f"https://{ip}:8080", IMAGE="pyfleet:local",
                  DIR="/opt/pyfleet")
    for key, value in values.items():
        template = template.replace("{{"+key+"}}", html.escape(value))
    if "{{" in template:
        raise ValueError("Incomplete template")
    return template


def merge(notes, labels, ct, mode, ip):
    tags = list(filter(None, re.split("[;, ]+", labels)))
    if "pyfleet-ignore" in tags:
        return notes, labels
    for tag in ("pyfleet", "python", "lxc", mode):
        if tag not in tags:
            tags.append(tag)
    if mode == "oci":
        return notes, ";".join(tags)
    card = render(ct, mode, ip)
    block = f"{BEGIN}\n{card}\n{END}"
    if BEGIN in notes or END in notes:
        if notes.count(BEGIN) != 1 or notes.count(END) != 1 or notes.index(BEGIN) > notes.index(END):
            raise ValueError("Invalid PyFleet markers")
        notes = notes.split(BEGIN)[0] + block + notes.split(END)[1]
    else:
        # Adopt an existing card only if it matches our original template exactly.
        for previous in re.findall(r"https://([0-9.]+):8080/", notes):
            old = render(ct, mode, previous)
            if old in notes:
                notes = notes.replace(old, block, 1)
                break
        else:
            notes = block + ("\n\n" + notes if notes else "")
    return notes, ";".join(tags)


def config(ct):
    raw = command("pct", "config", ct)
    return dict(line.split(": ", 1) for line in raw.splitlines() if ": " in line)


def sync(ct, pid, mode, dry):
    cfg = config(ct)
    if cfg.get("lock") or "pyfleet-ignore" in cfg.get("tags","").split(";"):
        return
    devices = json.loads(command("nsenter", "-t", str(pid), "-n", "--", "ip", "-j", "-4", "addr"))
    ip = address(cfg.get("net0",""), devices)
    if not ip:
        print(f"{ct} waiting for IPv4")
        return
    notes = unquote(cfg.get("description", ""))
    labels = cfg.get("tags", "")
    new, tags = merge(notes, labels, ct, mode, ip)
    if new == notes and tags == labels:
        if dry:
            print(ct, mode, ip, "unchanged")
        return
    print(ct, mode, ip, "preview" if dry else "updating", tags, flush=True)
    if dry:
        return
    if config(ct) != cfg or command("lxc-info","-n",ct,"-pH") != str(pid):
        raise RuntimeError("Configuration changed during sync")
    changes = ["--tags", tags] if tags != labels else []
    if notes != new:
        changes.extend(["--description", new])
    command("pct", "set", ct, *changes)
    saved = config(ct)
    if unquote(saved.get("description","")).strip() != new.strip() or set(saved["tags"].split(";")) != set(tags.split(";")):
        raise RuntimeError("Verification failed")
    print(ct, "verified")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    failed = False
    for ct, pid, mode in set(discover()):
        try:
            sync(ct, pid, mode, args.dry_run)
        except Exception as exc:
            print(ct, type(exc).__name__, getattr(exc, "stderr", "") or "", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
