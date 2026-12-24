"""Prueba local de Chromium y del archivo de estado, sin consultar sitios externos."""
import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--estado", type=Path, required=True)
path = parser.parse_args().estado
previous = json.loads(path.read_text()) if path.exists() else {"runs": 0}
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True)
    page = browser.new_page()
    page.set_content("<title>PyFleet OK</title><h1>Chromium</h1>")
    state = dict(runs=previous["runs"] + 1, title=page.title(),
                 chromium=browser.version, python=sys.version.split()[0])
    browser.close()
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(state))
print(state)
