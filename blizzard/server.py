"""Servidor HTTP local: sirve el marco, descubre las herramientas y reparte sus peticiones."""

import importlib.util
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import core, targets
from .core import Bytes, UserError

HOST = "127.0.0.1"
MAX_BODY = 512 * 1024 * 1024
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html",
         ".svg": "image/svg+xml", ".json": "application/json", ".png": "image/png"}


class Tool:
    def __init__(self, folder):
        self.folder = folder
        self.id = folder.name
        self.error = None
        self.routes = {}
        self.info = {"name": folder.name, "description": "", "icon": "", "order": 999}
        try:
            self.info.update(json.loads((folder / "tool.json").read_text("utf-8")))
            if not (folder / "web" / "index.html").is_file():
                raise UserError("Falta web/index.html.")
            backend = folder / "backend.py"
            if backend.is_file():
                spec = importlib.util.spec_from_file_location(f"blizzard_tool_{self.id}", backend)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                self.routes = module.ROUTES
        except Exception as exc:  # una herramienta rota no debe impedir abrir las demás
            self.error = f"{type(exc).__name__}: {exc}"

    def public(self):
        return {"id": self.id, "error": self.error,
                **{k: self.info[k] for k in ("name", "description", "icon", "order")}}


def discover(folder=None):
    folder = folder or core.TOOLS_DIR
    found = [Tool(d) for d in sorted(folder.iterdir()) if re.fullmatch(r"[a-z0-9_-]+", d.name)
             and (d / "tool.json").is_file()]
    return {t.id: t for t in sorted(found, key=lambda t: (t.info["order"], t.id))}


class Clients:
    """Ventanas abiertas. El servidor termina cuando no queda ninguna."""

    TIMEOUT = 150  # las ventanas en segundo plano ralentizan sus temporizadores
    RELOAD = 8  # margen para que una recarga vuelva a anunciarse

    def __init__(self, grace=45):
        self.lock = threading.Lock()
        self.until = {"_arranque": time.time() + grace}

    def beat(self, client):
        with self.lock:
            self.until.pop("_arranque", None)
            self.until[client] = time.time() + self.TIMEOUT

    def bye(self, client):
        with self.lock:
            if client in self.until:
                self.until[client] = time.time() + self.RELOAD

    def alive(self, now=None):
        now = now or time.time()
        with self.lock:
            self.until = {c: t for c, t in self.until.items() if t > now}
            return bool(self.until)


# ---------------------------------------------------------------- rutas comunes

def get_state(req):
    cfg = core.load_config()
    recents = [targets.describe_recent(p) for p in cfg.get("recents", []) if Path(p).exists()]
    last = cfg.get("last_target")
    state = {"recents": recents, "last": last if last and Path(last).exists() else None}
    if req.query.get("detected") != "0":
        state["detected"] = targets.detected_packs()
    return state


def get_target(req):
    target, info = targets.resolve_target(req.query.get("path", ""))
    ns = req.query.get("ns") or info["namespace"]
    info["namespace"] = ns
    info["sounds"] = targets.list_sounds(target, ns) if targets.NAMESPACE_RE.match(ns) else []
    return info


def get_sound(req):
    target, _ = targets.resolve_target(req.query.get("path", ""))
    data = target.read(targets.sound_file_rel(req.query.get("name", ""), req.query.get("ns", "minecraft")))
    if data is None:
        raise UserError("Archivo no encontrado.")
    return Bytes(data, "audio/ogg")


def get_status(req):
    need = [("yt-dlp", "descargar de YouTube"), ("ffmpeg", "convertir canciones")]
    missing = [{"name": n, "affects": a, "fix": f"winget install {n}"} for n, a in need if not shutil.which(n)]
    if not core.ENGINE.is_file():
        missing.append({"name": "blizzard-engine", "affects": "los mapas de audio", "fix": "engine\\build.ps1"})
    return {"missing": missing}


def post_remember(req):
    _, info = targets.resolve_target(str(req.data.get("path", "")))
    core.remember_target(info["path"], req.data.get("ns"))
    return {"ok": True}


def post_reveal(req):
    p = Path(str(req.data.get("path", "")))
    if p.is_file():
        subprocess.Popen(["explorer", "/select,", str(p)])
    elif p.is_dir():
        os.startfile(str(p))
    return {"ok": True}


def post_forget(req):
    core.forget_target(req.data.get("path"))
    return {"ok": True}


COMMON = {
    ("GET", "ping"): lambda req: {"app": "blizzard"},
    ("GET", "tools"): lambda req: {"tools": [t.public() for t in req.server.tools.values()]},
    ("GET", "state"): get_state,
    ("GET", "status"): get_status,
    ("GET", "target"): get_target,
    ("GET", "sound"): get_sound,
    ("POST", "remember"): post_remember,
    ("POST", "pick"): lambda req: {"path": targets.native_dialog(
        req.data.get("kind", "folder"), req.data.get("initial"), req.data.get("name"))},
    ("POST", "newpack"): lambda req: {"path": targets.create_pack(req.data)},
    ("POST", "reveal"): post_reveal,
    ("POST", "forget"): post_forget,
}


class Request:
    def __init__(self, server, query, body, is_json):
        self.server, self.query, self.body = server, query, body
        self.data = {}
        if is_json and body:
            self.data = json.loads(body)
            if not isinstance(self.data, dict):
                raise ValueError


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def reply(self, status, body, ctype, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, payload):
        self.reply(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def send_bytes(self, data, ctype):
        """Con soporte de Range, para que <audio> pueda desplazarse."""
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        total = len(data)
        if not (m and total and (m.group(1) or m.group(2))):
            return self.reply(200, data, ctype, [("Accept-Ranges", "bytes")])
        if m.group(1):
            start, end = int(m.group(1)), int(m.group(2) or total - 1)
        else:
            start, end = max(0, total - int(m.group(2))), total - 1
        end = min(end, total - 1)
        if start > end:
            return self.reply(416, b"", ctype, [("Content-Range", f"bytes */{total}")])
        self.reply(206, data[start:end + 1], ctype,
                   [("Accept-Ranges", "bytes"), ("Content-Range", f"bytes {start}-{end}/{total}")])

    def origin_ok(self):
        port = self.server.server_address[1]
        allowed = (f"{HOST}:{port}", f"localhost:{port}")
        origin = self.headers.get("Origin")
        return self.headers.get("Host", "") in allowed and (origin is None or origin in [f"http://{h}" for h in allowed])

    def static(self, base, rel):
        base = base.resolve()
        path = (base / (rel or "index.html")).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            return self.send_json(404, {"error": "No encontrado"})
        ctype = TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        self.send_bytes(path.read_bytes(), ctype)

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def handle_request(self, method):
        url = urlparse(self.path)
        path = unquote(url.path).strip("/")
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self.close_connection = True
            return self.send_json(413, {"error": "El archivo es demasiado grande."})
        body = self.rfile.read(length) if length else b""
        if not self.origin_ok():
            return self.send_json(403, {"error": "Prohibido"})
        if method == "POST" and path == "api/bye":  # sendBeacon no puede añadir cabeceras
            self.server.clients.bye(query.get("client", ""))
            return self.send_json(200, {"ok": True})
        if method == "POST" and self.headers.get("X-Blizzard") != "1":
            return self.send_json(403, {"error": "Prohibido"})
        if path == "api/heartbeat":
            self.server.clients.beat(query.get("client", ""))
            return self.send_json(200, {"ok": True})

        routes, base, rel = COMMON, core.WEB_DIR, path
        if path.startswith("t/"):
            _, tool_id, *rest = path.split("/", 2)
            tool = self.server.tools.get(tool_id)
            if not tool:
                return self.send_json(404, {"error": "Herramienta desconocida"})
            routes, base, rel = tool.routes, tool.folder / "web", rest[0] if rest else ""
        if not rel.startswith("api/"):
            if method == "POST":
                return self.send_json(404, {"error": "No encontrado"})
            return self.static(base, rel)
        route = routes.get((method, rel[4:]))
        if not route:
            return self.send_json(404, {"error": "No encontrado"})
        try:
            is_json = "json" in (self.headers.get("Content-Type") or "")
            result = route(Request(self.server, query, body, is_json))
        except UserError as exc:
            return self.send_json(400, {"error": str(exc)})
        except (KeyError, TypeError, ValueError) as exc:
            return self.send_json(400, {"error": f"Datos inválidos: {exc}"})
        except OSError as exc:
            return self.send_json(500, {"error": f"No se pudo leer o escribir: {exc}"})
        except Exception as exc:  # siempre se responde: una petición muda dejaría la interfaz esperando
            return self.send_json(500, {"error": f"Error inesperado: {exc}"})
        if isinstance(result, Bytes):
            return self.send_bytes(result.data, result.ctype)
        self.send_json(200, result)


class Server(ThreadingHTTPServer):
    # En Windows, SO_REUSEADDR permitiría a dos programas ocupar el mismo puerto.
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, port, tools_dir=None):
        super().__init__((HOST, port), Handler)
        self.tools = discover(tools_dir)
        self.clients = Clients()
