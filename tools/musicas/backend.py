"""Músicas: de un enlace de YouTube a un sonido dentro de un pack o mod. Procede de Sound Studio."""

import array
import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from blizzard.core import DATA_DIR, NO_WINDOW, Bytes, UserError, program, remember_target, write_lock
from blizzard.targets import (NAMESPACE_RE, PACK_MCMETA, SOUND_NAME_RE, datagen_lang, dump_json, exclusive_files,
                              java_string, map_rel, read_json, resolve_target, sound_file_rel, update_generated_lang)

CACHE_DIR = DATA_DIR / "youtube"
ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com",
                 "music.youtube.com", "youtu.be", "www.youtu.be"}
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{6,20}$")
AUDIO_EXTS = (".webm", ".m4a", ".opus", ".ogg", ".mp3", ".mp4", ".aac", ".wav")
PEAKS_PER_SECOND = 100
PEAK_RATE = 8000  # muestras por segundo para dibujar la onda

jobs = {}
jobs_lock = threading.Lock()


def validate_url(url):
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None
    if (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
        return None
    return url


def guess_video_id(url):
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.endswith("youtu.be"):
        vid = parsed.path.strip("/").split("/")[0]
    elif parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
        vid = parsed.path.split("/")[2]
    else:
        vid = (parse_qs(parsed.query).get("v") or [""])[0]
    return vid if VIDEO_ID_RE.match(vid or "") else None


def cached_audio(video_id):
    for ext in AUDIO_EXTS:
        p = CACHE_DIR / f"{video_id}{ext}"
        if p.is_file():
            return p
    return None


def update_job(job_id, **fields):
    with jobs_lock:
        jobs[job_id].update(fields)


def compute_peaks(audio_path, duration):
    """Return base64 bytes, one 0-255 peak per 1/PEAKS_PER_SECOND s."""
    bucket = PEAK_RATE // PEAKS_PER_SECOND
    proc = subprocess.Popen(
        [program("ffmpeg"), "-v", "error", "-i", str(audio_path), "-ac", "1", "-ar", str(PEAK_RATE),
         "-f", "s16le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    out = bytearray()
    chunk_bytes = bucket * 2 * 4000
    leftover = b""
    while True:
        data = proc.stdout.read(chunk_bytes)
        if not data:
            break
        data = leftover + data
        usable = len(data) - (len(data) % (bucket * 2))
        leftover = data[usable:]
        samples = array.array("h")
        samples.frombytes(data[:usable])
        for i in range(0, len(samples), bucket):
            seg = samples[i:i + bucket]
            peak = max(max(seg), -min(seg))
            out.append(min(255, peak >> 7))
    proc.wait()
    return base64.b64encode(bytes(out)).decode("ascii")


def run_fetch(job_id, url):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        vid = guess_video_id(url)
        meta_file = CACHE_DIR / f"{vid}.json" if vid else None
        audio = cached_audio(vid) if vid else None
        if not (audio and meta_file and meta_file.is_file()):
            audio, meta_file = download_audio(job_id, url)
        meta = json.loads(meta_file.read_text("utf-8"))
        update_job(job_id, status="analyzing", percent=100.0, title=meta.get("title", ""))
        duration = float(meta.get("duration") or 0)
        peaks_file = CACHE_DIR / f"{meta['id']}.peaks"
        if peaks_file.is_file():
            peaks = peaks_file.read_text("ascii")
        else:
            peaks = compute_peaks(audio, duration)
            peaks_file.write_text(peaks, "ascii")
        if not duration:
            duration = len(base64.b64decode(peaks)) / PEAKS_PER_SECOND
        update_job(job_id, status="done", video={
            "id": meta["id"], "title": meta.get("title", ""), "uploader": meta.get("uploader", ""),
            "duration": duration, "peaks": peaks, "peaksPerSecond": PEAKS_PER_SECOND,
        })
    except UserError as exc:
        update_job(job_id, status="error", error=str(exc))
    except Exception as exc:  # noqa: BLE001 - surface anything to the UI
        update_job(job_id, status="error", error=f"Error inesperado: {exc}")


def download_audio(job_id, url):
    meta_tmp = CACHE_DIR / f"meta-{job_id}.json"
    cmd = [
        program("yt-dlp"), "--no-playlist", "--newline", "--progress", "--no-simulate",
        "-f", "bestaudio/best",
        "--progress-template", "download:PROGRESS|%(progress._percent_str)s",
        "--print-to-file", "after_move:%(.{id,title,duration,uploader})j", str(meta_tmp),
        "-o", str(CACHE_DIR / "%(id)s.%(ext)s"),
        "--", url,
    ]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=env, creationflags=NO_WINDOW)
    last_error = ""
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace").strip()
        if line.startswith("PROGRESS|"):
            try:
                update_job(job_id, status="downloading",
                           percent=float(line.split("|", 1)[1].strip().rstrip("%")))
            except ValueError:
                pass
        elif line.startswith("ERROR:"):
            last_error = line[6:].strip()
    proc.wait()
    if proc.returncode != 0 or not meta_tmp.is_file():
        raise UserError(last_error or f"yt-dlp terminó con código {proc.returncode}")
    meta = json.loads(meta_tmp.read_text("utf-8").strip().splitlines()[-1])
    meta_file = CACHE_DIR / f"{meta['id']}.json"
    meta_file.write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    meta_tmp.unlink(missing_ok=True)
    audio = cached_audio(meta["id"])
    if not audio:
        raise UserError("La descarga terminó pero no se encontró el audio.")
    return audio, meta_file


def convert(video_id, start, end, stereo, fade_in, fade_out, volume):
    src = cached_audio(video_id)
    if not src:
        raise UserError("El audio ya no está en caché; vuelve a cargar el enlace.")
    dur = end - start
    if dur <= 0.05:
        raise UserError("El recorte es demasiado corto.")
    filters = []
    if abs(volume - 1.0) > 0.001:
        filters.append(f"volume={volume:.3f}")
    if fade_in > 0:
        filters.append(f"afade=t=in:st=0:d={min(fade_in, dur):.3f}")
    if fade_out > 0:
        fo = min(fade_out, dur)
        filters.append(f"afade=t=out:st={dur - fo:.3f}:d={fo:.3f}")
    fd, out = tempfile.mkstemp(suffix=".ogg")
    os.close(fd)
    cmd = [program("ffmpeg"), "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}",
           "-i", str(src), "-vn", "-map_metadata", "-1", "-ac", "2" if stereo else "1",
           "-ar", "44100", "-c:a", "libvorbis", "-q:a", "6"]
    if filters:
        cmd += ["-af", ",".join(filters)]
    cmd.append(out)
    try:
        res = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW)
        if res.returncode != 0:
            raise UserError("ffmpeg falló: " + res.stderr.decode("utf-8", "replace")[-400:])
        return Path(out).read_bytes()
    finally:
        os.unlink(out)


def add_sound(data):
    target, info = resolve_target(str(data.get("target", "")))
    ns = str(data.get("namespace", "")).strip().lower()
    name = str(data.get("name", "")).strip().lower()
    if not NAMESPACE_RE.match(ns):
        raise UserError("Namespace inválido: usa minúsculas, números, _ . -")
    if not SOUND_NAME_RE.match(name):
        raise UserError("Nombre inválido: usa minúsculas, números, _ - y puntos (ej. pantheon.fountain.1).")
    mode = data.get("mode", "new")  # new | replace | variant
    video_id = str(data.get("videoId", ""))
    if not VIDEO_ID_RE.match(video_id):
        raise UserError("Primero carga un audio.")
    ogg = convert(video_id, float(data["start"]), float(data["end"]), bool(data.get("stereo", True)),
                  float(data.get("fadeIn", 0)), float(data.get("fadeOut", 0)),
                  max(0.0, min(4.0, float(data.get("volume", 1)))))
    stream = bool(data.get("stream", True))
    subtitle = str(data.get("subtitle", "")).strip()

    with write_lock:
        sounds_rel = f"assets/{ns}/sounds.json"
        sounds = read_json(target, sounds_rel)
        existing = sounds.get(name)
        if existing and mode == "new":
            return {"exists": True}
        base = name.replace(".", "/")
        changes = {}
        entry = existing if (existing and mode == "variant") else {}
        if mode == "replace" and existing:
            # Lo que otro evento también use se conserva; cada .ogg que desaparece se lleva su mapa.
            for rel in exclusive_files(sounds, name, ns):
                changes[rel] = None
                if map_rel(rel):
                    changes[map_rel(rel)] = None
        path = base
        if mode == "variant" and existing:
            used = {sound_file_rel(s if isinstance(s, str) else s.get("name", ""), ns)
                    for s in existing.get("sounds", [])}
            n = 2
            while f"assets/{ns}/sounds/{path}.ogg" in used or target.read(f"assets/{ns}/sounds/{path}.ogg"):
                path = f"{base}_{n}"
                n += 1
        file_rel = f"assets/{ns}/sounds/{path}.ogg"
        changes[file_rel] = ogg
        # El mapa de este mismo .ogg se conserva: queda desactualizado y Blizzard Studio lo advierte.
        changes.pop(map_rel(file_rel), None)
        stale_map = target.read(map_rel(file_rel)) is not None
        sound = {"name": f"{ns}:{path}"}
        if stream:
            sound["stream"] = True
        entry = dict(entry)
        entry["sounds"] = list(entry.get("sounds", [])) + [sound]
        datagen = None
        if subtitle:
            key = f"subtitles.{ns}.{name}"
            entry["subtitle"] = key
            datagen = datagen_lang(info, ns)
            if not datagen:
                lang_rel = f"assets/{ns}/lang/en_us.json"
                lang = read_json(target, lang_rel)
                lang[key] = subtitle
                changes[lang_rel] = dump_json(lang)
        elif mode == "replace":
            entry.pop("subtitle", None)
        sounds[name] = entry
        changes[sounds_rel] = dump_json(sounds)
        if info["kind"] in ("pack", "zip"):
            # Make sure the pack.mcmeta is there and readable.
            if target.read("pack.mcmeta") is None:
                changes["pack.mcmeta"] = dump_json(PACK_MCMETA)
        target.apply(changes)
    remember_target(info["path"], ns)
    result = {
        "ok": True, "file": file_rel, "event": f"{ns}:{name}",
        "command": f"/playsound {ns}:{name} master @s",
        "size": len(ogg), "kind": info["kind"],
        "namespace": ns, "path": path, "staleMap": stale_map,
    }
    if datagen:
        with write_lock:
            update_generated_lang(datagen["lang"], key, subtitle)
        provider = datagen["provider"]
        result["datagen"] = {
            "line": f"builder.add({java_string(key)}, {java_string(subtitle)});",
            "provider": provider.name if provider else None,
            "providerPath": str(provider) if provider else None,
        }
    return result


def delete_sound(data):
    target, info = resolve_target(str(data.get("target", "")))
    ns, name = str(data.get("namespace", "")), str(data.get("event", ""))
    with write_lock:
        sounds_rel = f"assets/{ns}/sounds.json"
        sounds = read_json(target, sounds_rel)
        own = exclusive_files(sounds, name, ns)
        entry = sounds.pop(name, None)
        if entry is None:
            raise UserError("Ese sonido ya no existe.")
        changes = {sounds_rel: dump_json(sounds)}
        for rel in own:
            changes[rel] = None
            if map_rel(rel):
                changes[map_rel(rel)] = None
        sub = entry.get("subtitle")
        if sub:
            lang_rel = f"assets/{ns}/lang/en_us.json"
            lang = read_json(target, lang_rel)
            if sub in lang:
                lang.pop(sub)
                changes[lang_rel] = dump_json(lang)
        target.apply(changes)
        datagen = datagen_lang(info, ns) if sub else None
        if datagen:
            update_generated_lang(datagen["lang"], sub, None)
    return {"ok": True, "datagenKey": sub if datagen else None}


def post_fetch(req):
    url = validate_url(str(req.data.get("url", "")))
    if not url:
        raise UserError("Pega un enlace de YouTube válido.")
    job_id = uuid.uuid4().hex
    with jobs_lock:
        jobs[job_id] = {"id": job_id, "status": "starting", "percent": 0.0}
    threading.Thread(target=run_fetch, args=(job_id, url), daemon=True).start()
    return {"id": job_id}


def get_job(req):
    with jobs_lock:
        job = dict(jobs.get(req.query.get("id", ""), {}))
    if not job:
        raise UserError("Esa descarga ya no existe.")
    return job


def get_media(req):
    vid = req.query.get("id", "")
    audio = cached_audio(vid) if VIDEO_ID_RE.match(vid) else None
    if not audio:
        raise UserError("El audio ya no está en caché; vuelve a cargar el enlace.")
    return Bytes(audio.read_bytes(), "audio/mp4" if audio.suffix in (".m4a", ".mp4") else "audio/webm")


ROUTES = {
    ("POST", "fetch"): post_fetch,
    ("GET", "job"): get_job,
    ("GET", "media"): get_media,
    ("POST", "add"): lambda req: add_sound(req.data),
    ("POST", "delete"): lambda req: delete_sound(req.data),
}
