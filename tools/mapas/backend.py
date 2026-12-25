"""Mapas de audio: lista, análisis y guardado. Las reglas del formato las aplica siempre blizzard-engine."""

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from blizzard.core import (DATA_DIR, ENGINE, NO_WINDOW, Bytes, UserError, remember_target,
                           write_atomically, write_lock)
from blizzard.targets import NAMESPACE_RE, entry_files, map_rel, resolve_target

WORK = DATA_DIR / "mapas"
CACHE = WORK / "cache"
SCRATCH = WORK / "temporal"
AUDIO_ERRORS = {
    "IO": "No se puede leer el audio.",
    "UNSUPPORTED": "No es un audio compatible: se admiten Ogg Vorbis y WAV.",
    "CORRUPT": "El audio está dañado. Expórtelo de nuevo e inténtelo otra vez.",
    "EMPTY": "El archivo no contiene audio.",
    "TOO_LONG": "El audio supera la hora que admite el formato.",
    "INVALID_SETTINGS": "Los ajustes de análisis no son válidos.",
}

sources = {}  # token -> origen abierto
jobs = {}
lock = threading.Lock()
known = {}  # (destino, ruta, firma) -> huella del audio o resumen del mapa

shutil.rmtree(SCRATCH, ignore_errors=True)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def engine(command, payload):
    if not ENGINE.is_file():
        raise UserError("Falta bin\\blizzard-engine.exe. Genérelo con engine\\build.ps1.")
    r = subprocess.run([str(ENGINE), command], input=json.dumps(payload).encode("utf-8"),
                       capture_output=True, creationflags=NO_WINDOW)
    try:
        result = json.loads(r.stdout)
    except ValueError:
        raise UserError("El motor de mapas no ha respondido correctamente.")
    if r.returncode:
        raise UserError(f"El motor de mapas ha fallado: {result.get('detail', '')}")
    return result


def parse_maps(blobs):
    """Interpreta varios mapas (bytes) de una vez."""
    if not blobs:
        return []
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
        paths = []
        for i, blob in enumerate(blobs):
            p = Path(tmp) / f"{i}.json"
            p.write_bytes(blob)
            paths.append(str(p))
        return engine("parse", paths)


def mismatch(resource, expected):
    return {"code": "RESOURCE_MISMATCH", "path": "/source/resource", "detail": f"{resource} != {expected}"}


# ---------------------------------------------------------------- lista

def get_list(req):
    target, info = resolve_target(req.query.get("path", ""))
    ns = req.query.get("ns") or info["namespace"]
    if not NAMESPACE_RE.match(ns):
        raise UserError("Namespace inválido.")
    prefix = f"assets/{ns}/sounds/"
    oggs = {rel: sig for rel, sig in target.files(prefix).items() if rel.endswith(".ogg")}
    maps = target.files(f"assets/{ns}/audio_maps/")
    mapped = {rel: map_rel(rel) for rel in oggs if map_rel(rel) in maps}

    def key(rel, sig):
        return (info["path"], rel, sig)

    new_audio = [rel for rel in mapped if key(rel, oggs[rel]) not in known]
    for rel, data in target.read_many(new_audio):
        known[key(rel, oggs[rel])] = sha(data or b"")
    new_maps = [m for m in mapped.values() if key(m, maps[m]) not in known]
    blobs = [data or b"" for _, data in target.read_many(new_maps)]
    for rel, parsed in zip(new_maps, parse_maps(blobs)):
        known[key(rel, maps[rel])] = {"error": parsed["error"]} if not parsed["ok"] else {
            "sha256": parsed["map"]["sha256"], "resource": parsed["map"]["resource"],
            "events": len(parsed["map"]["events"])}

    items = []
    for rel in sorted(oggs):
        path = rel[len(prefix):-4]
        item = {"path": path, "state": "none", "events": 0, "error": None}
        if rel in mapped:
            brief = known[key(mapped[rel], maps[mapped[rel]])]
            error = brief.get("error")
            if not error and brief["resource"] != f"{ns}:{path}":
                error = mismatch(brief["resource"], f"{ns}:{path}")
            if error:
                item.update(state="error", error=error)
            else:
                same = brief["sha256"] == known[key(rel, oggs[rel])]
                item.update(state="ready" if same else "stale", events=brief["events"])
        items.append(item)
    info.update(namespace=ns, items=items)
    return info


# ---------------------------------------------------------------- orígenes

class PackSource:
    """Un .ogg de un pack o mod y el lugar que el formato asigna a su mapa."""

    def __init__(self, data):
        self.target_path = str(data["target"])
        self.ns, self.path = str(data["ns"]), str(data["path"])
        self.id = f"{self.ns}:{self.path}"
        self.ogg = f"assets/{self.ns}/sounds/{self.path}.ogg"
        if not NAMESPACE_RE.match(self.ns) or not re.fullmatch(r"[a-z0-9_.\-/]+", self.path) \
                or any(part in ("", ".", "..") for part in self.path.split("/")):
            raise UserError("El nombre de ese .ogg no es válido en Minecraft: use minúsculas, números, _ . - y carpetas.")
        self.map = map_rel(self.ogg)
        self.target()

    def target(self):
        return resolve_target(self.target_path)[0]

    def read_audio(self):
        return self.target().read(self.ogg)

    def audio_file(self):
        """El audio como archivo en disco; los de un .zip se extraen."""
        target = self.target()
        if hasattr(target, "root"):
            return target.root / self.ogg
        data = target.read(self.ogg)
        if data is None:
            raise UserError("Ese sonido ya no existe en el pack.")
        out = SCRATCH / f"{sha(data)}.ogg"
        if not out.is_file():
            write_atomically(out, data)
        return out

    def read_map(self):
        return self.target().read(self.map)

    def write_map(self, data):
        self.target().apply({self.map: data})
        remember_target(self.target_path, self.ns)

    def sound_hint(self):
        """El evento de sounds.json que usa este .ogg, si se conoce."""
        try:
            sounds = json.loads((self.target().read(f"assets/{self.ns}/sounds.json") or b"{}").decode("utf-8-sig"))
            for event, entry in sounds.items():
                if self.ogg in entry_files(entry, self.ns) and re.fullmatch(r"[a-z0-9_.\-/]+", event):
                    return f"{self.ns}:{event}"
        except (ValueError, AttributeError):
            pass
        return self.id

    def info(self):
        return {"kind": "pack", "title": self.id, "resource": self.id, "sound": self.sound_hint(),
                "where": self.map, "target": self.target_path, "ns": self.ns, "path": self.path}


class LooseSource:
    """Archivos sueltos: un audio, un mapa o ambos. Sin mapa conocido, al guardar se pregunta dónde."""

    def __init__(self, data):
        self.audio = Path(data["audio"]) if data.get("audio") else None
        self.map = Path(data["map"]) if data.get("map") else None
        self.name = data.get("name")
        for p in (self.audio, self.map):
            if p and not p.is_file():
                raise UserError(f"No se encuentra {p.name}.")
        # Lo arrastrado llega como copia temporal: se lee, pero guardar ahí perdería el trabajo.
        self.initial = self.read_map()
        if data.get("uploaded"):
            self.map = None

    def read_audio(self):
        return self.audio.read_bytes() if self.audio and self.audio.is_file() else None

    def audio_file(self):
        if not self.audio:
            raise UserError("Abra primero el audio de este mapa.")
        return self.audio

    def read_map(self):
        return self.map.read_bytes() if self.map and self.map.is_file() else None

    def write_map(self, data):
        write_atomically(self.map, data)

    def info(self):
        shown = self.name or (self.map or self.audio).name
        stem = Path(self.name or (self.audio or self.map).name).stem
        clean = re.sub(r"[^a-z0-9_.\-]", "_", stem.lower()) or "audio"
        return {"kind": "loose", "title": shown, "resource": f"example:{clean}",
                "sound": f"example:{clean}", "where": str(self.map) if self.map else None}


def source_of(token):
    source = sources.get(token)
    if not source:
        raise UserError("Este editor pertenece a una sesión anterior de Blizzard Studio. Guarde una copia y vuelva a abrirlo.")
    return source


def post_open(req):
    source = PackSource(req.data) if req.data.get("target") else LooseSource(req.data)
    audio = source.read_audio()
    blob = source.initial if isinstance(source, LooseSource) else source.read_map()
    if audio is None and blob is None:
        raise UserError("Ese sonido ya no existe.")
    result = {"map": None, "mapError": None, "rev": sha(blob) if blob is not None else None,
              "audioSha": sha(audio) if audio is not None else None, **source.info()}
    if blob is not None:
        parsed = parse_maps([blob])[0]
        if parsed["ok"] and result["kind"] == "pack" and parsed["map"]["resource"] != result["resource"]:
            result["mapError"] = mismatch(parsed["map"]["resource"], result["resource"])
        elif parsed["ok"]:
            result["map"] = parsed["map"]
        else:
            result["mapError"] = parsed["error"]
    token = uuid.uuid4().hex
    sources[token] = source
    return {"token": token, **result}


def post_attach(req):
    """Asocia un audio a un mapa suelto que se abrió sin él."""
    source = source_of(req.data.get("token"))
    if not isinstance(source, LooseSource):
        raise UserError("El audio de este mapa es el del propio pack.")
    source.audio = LooseSource({"audio": req.data["audio"]}).audio
    return {"audioSha": sha(source.read_audio())}


def post_upload(req):
    """Recibe un archivo arrastrado a la ventana: el navegador entrega su contenido, no su ruta."""
    name = Path(req.query.get("name", "")).name
    suffix = Path(name).suffix.lower()
    if suffix not in (".ogg", ".wav", ".json"):
        raise UserError("Arrastre un audio .ogg o .wav, o un mapa .json.")
    path = SCRATCH / uuid.uuid4().hex / f"archivo{suffix}"
    write_atomically(path, req.body)
    return {"path": str(path), "name": name, "kind": "map" if suffix == ".json" else "audio"}


def get_audio(req):
    path = source_of(req.query.get("token")).audio_file()
    if not path.is_file():
        raise UserError("El audio ya no existe.")
    return Bytes(path.read_bytes(), "audio/wav" if path.suffix.lower() == ".wav" else "audio/ogg")


# ---------------------------------------------------------------- análisis

def engine_settings(s):
    band = s.get("band")
    return {"window_ms": int(s["windowMs"]), "max_duration_ms": 3_600_000, "onsets": {
        "enabled": bool(s["suggest"]), "sensitivity": float(s["sensitivity"]),
        "min_spacing_ms": int(s["minSpacingMs"]), "min_strength": float(s["minStrength"]),
        "band_hz": [float(band[0]), float(band[1])] if band else None}}


def post_analyze(req):
    if not ENGINE.is_file():
        raise UserError("Falta bin\\blizzard-engine.exe. Genérelo con engine\\build.ps1.")
    audio = source_of(req.data.get("token")).audio_file()
    settings = engine_settings(req.data["settings"])
    job_id = uuid.uuid4().hex
    folder = SCRATCH / f"analisis-{job_id}"
    folder.mkdir(parents=True)
    (folder / "ajustes.json").write_text(json.dumps(settings))
    process = subprocess.Popen(
        [str(ENGINE), "analyze", str(audio), "--settings", str(folder / "ajustes.json"), "--cache-dir", str(CACHE),
         "--out", str(folder / "resultado.json"), "--wave", str(folder / "onda.bin")],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", creationflags=NO_WINDOW)
    job = {"status": "running", "frames": 0, "error": None, "process": process, "folder": folder}
    with lock:
        jobs[job_id] = job
    threading.Thread(target=watch, args=(job,), daemon=True).start()
    return {"id": job_id}


def watch(job):
    process = job["process"]
    with process:
        for line in process.stderr:
            if line.startswith("PROGRESS "):
                job["frames"] = int(line.split()[1])
        out = process.stdout.read()
    if job["status"] == "cancelled":
        shutil.rmtree(job["folder"], ignore_errors=True)
    elif process.returncode == 0:
        job["status"] = "done"
    else:
        try:
            code = json.loads(out).get("code")
        except ValueError:
            code = None
        job["error"] = AUDIO_ERRORS.get(code, "El análisis se ha interrumpido de forma inesperada.")
        job["status"] = "error"


def job_of(req):
    job = jobs.get(req.query.get("id") or req.data.get("id"))
    if not job:
        raise UserError("Ese análisis ya no existe.")
    return job


def get_job(req):
    job = job_of(req)
    return {"status": job["status"], "frames": job["frames"], "error": job["error"]}


def post_cancel(req):
    job = job_of(req)
    if job["status"] == "running":
        job["status"] = "cancelled"
        job["process"].kill()
    return {"ok": True}


def post_discard(req):
    """La página ya tiene el resultado: libera sus archivos."""
    shutil.rmtree(job_of(req)["folder"], ignore_errors=True)
    jobs.pop(req.data.get("id"), None)
    return {"ok": True}


# ---------------------------------------------------------------- guardado

def post_save(req):
    source = source_of(req.data.get("token"))
    doc = dict(req.data["doc"])
    copy_to = req.data.get("copyTo")
    if isinstance(source, PackSource):
        doc["resource"] = source.id
    built = engine("build", doc)
    if not built["ok"]:
        return {"ok": False, "problems": built["problems"]}
    data = built["json"].encode("utf-8")
    if copy_to:  # el propio diálogo de Windows ya ha confirmado la sustitución
        write_atomically(copy_to, data)
        return {"ok": True, "where": str(copy_to)}
    with write_lock:
        if isinstance(source, LooseSource) and req.data.get("saveTo"):
            source.map = Path(req.data["saveTo"])
        elif isinstance(source, LooseSource) and not source.map:
            return {"ok": False, "needsPath": True}
        elif not req.data.get("force"):
            current, audio = source.read_map(), source.read_audio()
            conflict = []
            if (sha(current) if current is not None else None) != req.data.get("rev"):
                conflict.append("map")
            if (sha(audio) if audio is not None else None) != req.data.get("audioSha"):
                conflict.append("audio")
            if conflict:
                return {"ok": False, "conflict": conflict}
        source.write_map(data)
    return {"ok": True, "rev": sha(data), "where": source.info()["where"]}


ROUTES = {
    ("GET", "list"): get_list,
    ("POST", "open"): post_open,
    ("POST", "attach"): post_attach,
    ("POST", "upload"): post_upload,
    ("GET", "audio"): get_audio,
    ("POST", "analyze"): post_analyze,
    ("GET", "job"): get_job,
    ("GET", "result"): lambda req: json.loads((job_of(req)["folder"] / "resultado.json").read_text("utf-8")),
    ("GET", "wave"): lambda req: Bytes((job_of(req)["folder"] / "onda.bin").read_bytes()),
    ("POST", "cancel"): post_cancel,
    ("POST", "discard"): post_discard,
    ("POST", "save"): post_save,
}
