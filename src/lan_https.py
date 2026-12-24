"""First boot of a LAN-only OCI panel. Runs as the panel user."""
import asyncio
import ipaddress
import socket
import subprocess
import tempfile
from pathlib import Path

import psutil


PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


async def address():
    for _ in range(60):
        for item in psutil.net_if_addrs().get("eth0", ()):
            if item.family == socket.AF_INET:
                ip = ipaddress.IPv4Address(item.address)
                if any(ip in subnet for subnet in PRIVATE):
                    return str(ip)
        await asyncio.sleep(1)
    raise RuntimeError("No private IPv4 address on eth0. Check DHCP or set a static LAN IP.")


def certificate(vault, address):
    # A manually supplied pair always takes precedence. Never overwrite it.
    cert, key = vault / "lan.crt", vault / "lan.key"
    if cert.exists() or key.exists():
        if not (cert.is_file() and key.is_file()):
            raise RuntimeError("Provide both lan.crt and lan.key in the vault")
        return cert, key

    ip = ipaddress.IPv4Address(address)
    folder = vault / "auto-https"
    folder.mkdir(mode=0o700, exist_ok=True)
    key = folder / "lan.key"
    cert = folder / f"{ip}.crt"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp)
        if not key.exists():
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt",
                            "rsa_keygen_bits:2048", "-out", stage / "key"],
                           check=True, stderr=subprocess.DEVNULL)
            (stage / "key").chmod(0o600)
            (stage / "key").replace(key)
        elif cert.exists() and subprocess.run(
            ["openssl", "x509", "-in", cert, "-noout", "-checkend", "2592000"],
            stdout=subprocess.DEVNULL
        ).returncode == 0:
            return cert, key
        subprocess.run(["openssl", "req", "-new", "-x509", "-sha256", "-days", "365",
                        "-key", key, "-subj", f"/CN={ip}", "-addext", f"subjectAltName=IP:{ip}",
                        "-addext", "basicConstraints=critical,CA:FALSE",
                        "-addext", "extendedKeyUsage=serverAuth", "-out", stage / "cert"], check=True)
        (stage / "cert").replace(cert)
    return cert, key
