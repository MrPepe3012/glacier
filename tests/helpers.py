import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BLIZZARD_DATA", tempfile.mkdtemp(prefix="blizzard-test-"))

from blizzard.server import Server  # noqa: E402

AF = ROOT.parent / "audio-framework"
OGG = (AF / "fixtures/audio/pulses.ogg").read_bytes()
OGG2 = (AF / "fixtures/audio/pulses_stereo_22k.ogg").read_bytes()


class Client:
    def __init__(self, tools_dir=None):
        self.server = Server(0, tools_dir)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def raw(self, path, body=None, headers=None):
        h = {"X-Blizzard": "1", "Content-Type": "application/json"}
        h.update(headers or {})
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/{path}", body, h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def __call__(self, path, body=None, headers=None):
        status, data = self.raw(path, body, headers)
        return status, json.loads(data)


def make_target(kind, root, files):
    """Crea un pack, un .zip o un mod temporal con `files` ({ruta en assets: bytes})."""
    root = Path(root)
    if kind == "zip":
        path = root / "pack.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("pack.mcmeta", "{}")
            for rel, data in files.items():
                z.writestr(rel, data)
        return path
    path = root / kind
    base = path / "src/main/resources" if kind == "mod" else path
    base.mkdir(parents=True)
    (base / ("fabric.mod.json" if kind == "mod" else "pack.mcmeta")).write_text('{"id": "demo"}')
    for rel, data in files.items():
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_bytes(data)
    return path
