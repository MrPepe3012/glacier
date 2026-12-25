"""Arranque: una sola instancia, su ventana y su cierre."""

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from . import core
from .server import HOST, Server

PORTS = range(8790, 8800)


def is_blizzard(port):
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/ping", timeout=0.6) as r:
            return json.loads(r.read()).get("app") == "blizzard"
    except (OSError, ValueError, AttributeError):
        return False


def find_edge():
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if os.environ.get(base):
            p = Path(os.environ[base]) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.is_file():
                return str(p)
    return shutil.which("msedge")


def open_window(port):
    url = f"http://{HOST}:{port}/"
    edge = find_edge()
    if not edge:
        import webbrowser
        webbrowser.open(url)
        return
    subprocess.Popen([
        edge, f"--app={url}", f"--user-data-dir={core.DATA_DIR / 'window'}", "--window-size=1360,880",
        "--no-first-run", "--no-default-browser-check", "--disable-features=Translate",
        "--autoplay-policy=no-user-gesture-required"])


def main():
    forced = os.environ.get("BLIZZARD_PORT")
    server = None
    for port in [int(forced)] if forced else PORTS:
        try:
            server = Server(port)
            break
        except OSError:
            if is_blizzard(port):
                return open_window(port)
    if server is None:
        raise SystemExit("No hay ningún puerto libre para Blizzard Studio.")
    core.import_legacy()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if os.environ.get("BLIZZARD_NO_WINDOW") == "1":
        print(f"Blizzard Studio en http://{HOST}:{port}", flush=True)
        while True:
            time.sleep(1)
    open_window(port)
    while server.clients.alive():
        time.sleep(2)
    server.shutdown()
