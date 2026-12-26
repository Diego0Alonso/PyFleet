"""Portable, authenticated service backups. Only accept stored ZIP entries."""
import io
import json
import os
import secrets
import zipfile

from Crypto.Cipher import AES

import manager
from security import derive

MAGIC = b"PyFleet-v1"
AREAS = ("src", "storage")
LIMIT = manager.LIMIT
TOO_LARGE = "Migration exceeds 100 MiB or 10,000 entries"


def cipher_for(password, salt, nonce):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Use a migration password of 12 to 256 characters")
    cipher = AES.new(derive(password, salt), AES.MODE_GCM, nonce=nonce)
    cipher.update(MAGIC)
    return cipher


def destination(folder, name):
    parts = name.split("/")
    if (len(parts) < 2 or parts[0] not in AREAS or
            any(not p or p in (".", "..") or ":" in p or "\\" in p or p.endswith((" ", "."))
                or (manager.WINDOWS and os.path.isreserved(p)) for p in parts)):
        raise ValueError("Invalid path")
    return folder.joinpath(*parts)


def export_service(service, password):
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    cipher = cipher_for(password, salt, nonce)
    buf = io.BytesIO()
    with service.io_lock, service.lock, zipfile.ZipFile(buf, "w") as archive:
        if service.worker:
            raise ValueError("Stop the service before exporting")
        settings = dict(name=service.name, entry=service.entry, **service.runtime,
                        variables=service.variables, secrets=service.reveal(),
                        autostart=service.autostart, restart=service.restart)
        archive.writestr("settings.json", json.dumps(settings))
        for area in AREAS:
            root = service.folder / area
            if root.is_symlink() or root.is_junction():
                raise ValueError("Links are not allowed")
            for directory, dirs, files in root.walk(on_error=raise_io_error):
                for name in dirs + files:
                    path = directory / name
                    if path.is_symlink() or path.is_junction() or not (path.is_dir() or path.is_file()):
                        raise ValueError("Links are not allowed")
                    relative = path.relative_to(service.folder).as_posix()
                    destination(service.folder, relative)
                    if len(archive.filelist) > 10000 or buf.tell() + path.stat().st_size > LIMIT:
                        raise ValueError(TOO_LARGE)
                    archive.write(path, relative)
    if buf.tell() > LIMIT:
        raise ValueError(TOO_LARGE)
    encrypted, tag = cipher.encrypt_and_digest(buf.getbuffer())
    return MAGIC + salt + nonce + tag + encrypted


def raise_io_error(error):
    raise error


def restore_service(data, password, vault):
    offset = len(MAGIC)
    if bytes(data[:offset]) != MAGIC or not offset + 44 < len(data) <= LIMIT + offset + 44:
        raise ValueError("Invalid migration file")
    header = bytes(data[offset:offset + 44])
    cipher = cipher_for(password, header[:16], header[16:28])
    try:
        raw = cipher.decrypt_and_verify(data[offset + 44:], header[28:])
    except ValueError:
        raise ValueError("Incorrect migration password or damaged file") from None

    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if (len(entries) > 10001 or sum(e.file_size for e in entries) > LIMIT or
                any(e.compress_type != zipfile.ZIP_STORED or e.flag_bits & 1 for e in entries)):
            raise ValueError(TOO_LARGE)
        settings = json.loads(archive.read("settings.json"))

        def restore(folder):
            for item in entries:
                if item.filename == "settings.json":
                    continue
                path = destination(folder, item.filename.removesuffix("/"))
                if item.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("xb") as out:
                        out.write(archive.read(item))
                    if item.external_attr >> 16 & 0o100:
                        path.chmod(0o750)

        return manager.create(settings, vault, restore)
