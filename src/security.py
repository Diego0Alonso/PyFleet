import base64
import getpass
import hashlib
import json
import os
import secrets
from pathlib import Path

from Crypto.Cipher import AES

VAULT = Path(os.getenv("VAULT_DIR", ".vault")) / "admin.json"


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3,
                          maxmem=64 * 1024**2, dklen=32)


def provision(username, password, target=VAULT, minimum=8, initial=False):
    if not 1 <= len(username.strip()) <= 80 or not minimum <= len(password) <= 256:
        raise ValueError(f"Use a username of 1–80 characters and a password of {minimum}–256 characters.")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = json.loads(target.read_text())["key"] if target.exists() else secrets.token_hex(32)
    salt = secrets.token_bytes(16)
    record = dict(username=username.strip(), salt=salt.hex(), key=key,
                  verifier=derive(password, salt).hex())
    temp = target.with_suffix("." + secrets.token_hex(8) + ".tmp")
    with open(temp, "w", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
        json.dump(record, out)
    if initial:
        try:
            if os.name == "nt":
                temp.rename(target)  # Windows rejects an existing destination.
            else:
                os.link(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    else:
        temp.replace(target)


class Vault:
    def __init__(self, path=VAULT):
        if not path.exists():
            raise SystemExit("Create the account in the web panel first")
        self.account = json.loads(path.read_text())
        self.key = bytes.fromhex(self.account["key"])

    def verify(self, username, password):
        if not isinstance(password, str) or len(password) > 256:
            return False
        candidate = derive(password, bytes.fromhex(self.account["salt"]))
        return secrets.compare_digest(candidate.hex(), self.account["verifier"]) and username == self.account["username"]

    def seal(self, service_id, variables):
        cipher = AES.new(self.key, AES.MODE_GCM, nonce=secrets.token_bytes(12))
        cipher.update(service_id.encode())
        encrypted, tag = cipher.encrypt_and_digest(json.dumps(variables).encode())
        return base64.b64encode(cipher.nonce + tag + encrypted).decode()

    def unseal(self, service_id, data):
        raw = base64.b64decode(data, validate=True)
        cipher = AES.new(self.key, AES.MODE_GCM, nonce=raw[:12])
        cipher.update(service_id.encode())
        return json.loads(cipher.decrypt_and_verify(raw[28:], raw[12:28]))


if __name__ == "__main__":
    if not VAULT.exists():
        root = Path(os.getenv("DATA_DIR", "data"))
        if any("sealed" in json.loads(p.read_text()) for p in root.glob("*/service.json")):
            raise SystemExit("Encrypted services exist. Restore the original key volume.")
    username = input("Administrator username: ")
    password = getpass.getpass("Password (at least 8 characters): ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    try:
        provision(username, password)
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("Account saved. Start or restart PyFleet.")
