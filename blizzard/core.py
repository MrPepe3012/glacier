"""Rutas, configuración y piezas compartidas por todas las herramientas."""

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
TOOLS_DIR = ROOT / "tools"
ENGINE = ROOT / "bin" / "blizzard-engine.exe"
LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home()))
DATA_DIR = Path(os.environ.get("BLIZZARD_DATA") or LOCAL / "Blizzard")
CONFIG_FILE = DATA_DIR / "config.json"
LEGACY_CONFIG = LOCAL / "MCSoundStudio" / "config.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

write_lock = threading.RLock()  # todo lo que escribe en un pack o mod
_config_lock = threading.RLock()


class UserError(Exception):
    """Un error cuyo mensaje se muestra tal cual."""


class Bytes:
    """Respuesta binaria de una ruta."""

    def __init__(self, data, ctype="application/octet-stream"):
        self.data, self.ctype = data, ctype


def program(name):
    path = shutil.which(name)
    if not path:
        raise UserError(f"No se encuentra {name}. Instálelo con «winget install {name}» y reinicie Blizzard Studio.")
    return path


def _read(path):
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_config():
    with _config_lock:
        return _read(CONFIG_FILE)


def save_config(cfg):
    with _config_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), "utf-8")
        os.replace(tmp, CONFIG_FILE)


def import_legacy(source=None):
    """La primera vez, hereda los destinos recientes de Sound Studio. Solo lee el original."""
    if CONFIG_FILE.exists():
        return
    old = _read(source or LEGACY_CONFIG)
    save_config({k: old[k] for k in ("recents", "last_target", "namespaces") if k in old})


def remember_target(path, namespace=None):
    with _config_lock:
        cfg = load_config()
        cfg["recents"] = [path] + [r for r in cfg.get("recents", []) if r != path][:9]
        cfg["last_target"] = path
        if namespace:
            cfg.setdefault("namespaces", {})[path] = namespace
        save_config(cfg)


def forget_target(path):
    with _config_lock:
        cfg = load_config()
        cfg["recents"] = [r for r in cfg.get("recents", []) if r != path]
        if cfg.get("last_target") == path:
            cfg.pop("last_target")
        save_config(cfg)


def write_atomically(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
