"""Settings for Python services. All command arguments are passed without a shell."""
import os
import re
import shlex
import shutil
import sys
from pathlib import Path

PROFILES = {"basic": "Basic Python", "playwright": "Playwright + Chromium",
            "selenium": "Selenium + Chromium", "ffmpeg": "FFmpeg", "custom": "Custom"}
DEFAULT = f"{sys.version_info.major}.{sys.version_info.minor}"
PYTHONS = {DEFAULT: sys.executable}
for version in ("3.12", "3.14"):
    binary = os.getenv("PYFLEET_PYTHON_" + version.replace(".", "")) or shutil.which("python" + version)
    if version != DEFAULT and binary and Path(binary).is_file():
        PYTHONS[version] = binary

# Only the operator can extend the list of optional packages shown by the panel.
ALLOWED = sorted(set(os.getenv("PYFLEET_PACKAGES", "requests,httpx,beautifulsoup4,pillow").split(",")))
if not all(re.fullmatch(r"[a-zA-Z0-9][\w.-]*(?:==[\w.+-]+)?", name) for name in ALLOWED):
    raise ValueError("Check PYFLEET_PACKAGES. Use comma-separated package names.")


def options():
    return dict(profiles=PROFILES, versions=list(PYTHONS), packages=ALLOWED)


def arguments(text, storage):
    if not isinstance(text, str) or "\0" in text or len(text) > 8192:
        raise ValueError("Invalid or excessively long arguments")
    try:
        tokens = shlex.split(text)
    except ValueError as exc:
        raise ValueError("Check quotes and slashes in the arguments") from exc

    def substitute(value):
        if value == "/data" or value.startswith("/data/"):
            relative = value[6:].replace("\\", "/")
            if ".." in relative.split("/") or ":" in relative or relative.startswith("/"):
                raise ValueError("Invalid data path")
            return str(storage / relative)
        return value

    result = []
    for token in tokens:
        if token.startswith("-") and "=" in token:
            key, value = token.split("=", 1)
            result.append(key + "=" + substitute(value))
        else:
            result.append(substitute(token))
    return result


def settings(body, old, storage, restoring=False):
    config = dict(profile="basic", version=DEFAULT, args="", packages=[])
    config.update(old)
    config.update({key: body[key] for key in config if key in body})
    if config["profile"] not in PROFILES:
        raise ValueError("Unknown profile")
    if not restoring and config["version"] not in PYTHONS:
        raise ValueError("Python version is not installed")
    packages = config["packages"]
    if not isinstance(packages, list) or (not restoring and any(p not in ALLOWED for p in packages)):
        raise ValueError("Package not approved by the administrator")
    if config["profile"] != "custom":
        config["packages"] = []
    arguments(config["args"], storage)
    return config


def dependencies(config):
    profile = config["profile"]
    if profile == "playwright":
        return ["playwright"]
    if profile == "selenium":
        if not (shutil.which("chromium") and shutil.which("chromedriver")):
            raise ValueError("Chromium and ChromeDriver are required")
        return ["selenium"]
    if profile == "ffmpeg" and not shutil.which("ffmpeg"):
        raise ValueError("FFmpeg is required")
    if profile == "custom":
        if any(p not in ALLOWED for p in config["packages"]):
            raise ValueError("Update approved packages in Settings")
        return config["packages"]
    return []
