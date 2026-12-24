"""Build the same image used by Compose and export a docker load archive."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    subprocess.run(["docker", "build", "--pull", "-t", "pyfleet:local", "."], cwd=ROOT, check=True)
    subprocess.run(["docker", "image", "save", "-o", "pyfleet.tar.tmp", "pyfleet:local"], cwd=ROOT, check=True)
    (ROOT / "pyfleet.tar.tmp").replace(ROOT / "pyfleet.tar")
