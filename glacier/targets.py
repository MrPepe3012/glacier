"""Packs, .zip y mods como destinos. Procede de Sound Studio y lo comparten todas las herramientas."""

import json
import os
import re
import tempfile
import threading
import zipfile
from pathlib import Path

from .core import UserError, load_config, remember_target, write_atomically

SOUND_NAME_RE = re.compile(r"^[a-z0-9_\-]+(\.[a-z0-9_\-]+)*$")
NAMESPACE_RE = re.compile(r"^[a-z0-9_.\-]+$")
dialog_lock = threading.Lock()

PACK_MCMETA = {
    "pack": {
        "description": "",
        "pack_format": 15,
        "min_format": 15,
        "max_format": 999,
        "supported_formats": [15, 64],
    }
}


class FolderTarget:
    def __init__(self, root):
        self.root = Path(root)

    def read(self, rel):
        p = self.root / rel
        return p.read_bytes() if p.is_file() else None

    def names(self):
        assets = self.root / "assets"
        if not assets.is_dir():
            return []
        return sorted(d.name for d in assets.iterdir() if d.is_dir())

    def apply(self, changes):
        for rel, data in changes.items():
            p = self.root / rel
            if data is None:
                if p.is_file():
                    p.unlink()
            else:
                write_atomically(p, data)

    def files(self, prefix):
        """Rutas bajo `prefix` con una firma que cambia cuando cambia el archivo."""
        out = {}
        base = self.root / prefix
        for p in base.rglob("*") if base.is_dir() else []:
            if p.is_file():
                st = p.stat()
                out[p.relative_to(self.root).as_posix()] = (st.st_mtime_ns, st.st_size)
        return out

    def read_many(self, rels):
        for rel in rels:
            yield rel, self.read(rel)


class ZipTarget:
    def __init__(self, path):
        self.path = Path(path)
        with zipfile.ZipFile(self.path) as z:
            names = z.namelist()
        self.prefix = ""
        if "pack.mcmeta" not in names:
            metas = [n for n in names if n.endswith("/pack.mcmeta") and n.count("/") == 1]
            if metas:
                self.prefix = metas[0][: -len("pack.mcmeta")]

    def read(self, rel):
        with zipfile.ZipFile(self.path) as z:
            try:
                return z.read(self.prefix + rel)
            except KeyError:
                return None

    def names(self):
        with zipfile.ZipFile(self.path) as z:
            found = set()
            start = self.prefix + "assets/"
            for n in z.namelist():
                if n.startswith(start):
                    part = n[len(start):].split("/")[0]
                    if part and "/" in n[len(start):]:
                        found.add(part)
        return sorted(found)

    def apply(self, changes):
        full = {self.prefix + k: v for k, v in changes.items()}
        fd, tmp = tempfile.mkstemp(suffix=".zip", dir=self.path.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(self.path) as src, \
                    zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
                for info in src.infolist():
                    if info.filename in full:
                        continue
                    dst.writestr(info, src.read(info.filename))
                for name, data in full.items():
                    if data is not None:
                        # .ogg is already compressed; store it as-is.
                        method = zipfile.ZIP_STORED if name.endswith(".ogg") else zipfile.ZIP_DEFLATED
                        dst.writestr(name, data, compress_type=method)
            try:
                os.replace(tmp, self.path)
            except PermissionError:
                raise UserError("No se pudo escribir el .zip: está en uso. Cierra Minecraft "
                                "(o desactiva el pack) y vuelve a intentarlo.")
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def files(self, prefix):
        start = self.prefix + prefix
        with zipfile.ZipFile(self.path) as z:
            return {i.filename[len(self.prefix):]: (i.CRC, i.file_size)
                    for i in z.infolist() if i.filename.startswith(start) and not i.is_dir()}

    def read_many(self, rels):
        with zipfile.ZipFile(self.path) as z:
            for rel in rels:
                try:
                    yield rel, z.read(self.prefix + rel)
                except KeyError:
                    yield rel, None


def mod_ids(project):
    ids = []
    for f in list(project.rglob("fabric.mod.json"))[:5] + list(project.rglob("quilt.mod.json"))[:5]:
        if "build" in f.parts:
            continue
        try:
            data = json.loads(f.read_text("utf-8"))
            mid = data.get("id") or data.get("quilt_loader", {}).get("id")
            if mid and "$" not in mid:
                ids.append(mid)
        except (OSError, ValueError):
            pass
    for pattern in ("mods.toml", "neoforge.mods.toml"):
        for f in list(project.rglob(pattern))[:5]:
            if "build" in f.parts:
                continue
            for m in re.finditer(r'modId\s*=\s*"([^"$]+)"', f.read_text("utf-8", "replace")):
                ids.append(m.group(1))
    gp = project / "gradle.properties"
    if gp.is_file():
        m = re.search(r"^\s*(?:mod_id|modid|archives_base_name)\s*=\s*([a-z0-9_.\-]+)\s*$",
                      gp.read_text("utf-8", "replace"), re.M)
        if m:
            ids.append(m.group(1))
    return list(dict.fromkeys(ids))


def resolve_target(path):
    """Return (target, info) for a pack folder, pack .zip or mod project."""
    p = Path(path)
    if not p.exists():
        raise UserError("La ruta ya no existe.")
    preferred_ns = None
    suggested = []
    generated = project_root = None
    if p.is_file():
        if p.suffix.lower() != ".zip":
            raise UserError("Elige una carpeta o un archivo .zip.")
        try:
            t = ZipTarget(p)
        except zipfile.BadZipFile:
            raise UserError("El .zip está dañado o no es un zip.")
        if t.read("pack.mcmeta") is None:
            raise UserError("Ese .zip no tiene pack.mcmeta: no parece un resource pack.")
        kind, name = "zip", p.stem
    elif (p / "pack.mcmeta").is_file():
        t, kind, name = FolderTarget(p), "pack", p.name
    else:
        roots = [p / "src" / "main" / "resources"]
        subs = sorted(p.glob("*/src/main/resources"), key=lambda r: r.parts[-4] != "common")
        roots += subs
        mod_root = next((r for r in roots if r.is_dir()), None)
        if mod_root:
            t, kind, name = FolderTarget(mod_root), "mod", p.name
            suggested = mod_ids(p)
            generated = mod_root.parent / "generated"
            if generated.is_dir():
                project_root = p
        elif (p / "assets").is_dir():
            t, kind, name = FolderTarget(p), "resources", p.name
        elif p.name == "assets":
            t, kind, name = FolderTarget(p.parent), "resources", p.parent.name
        elif p.parent.name == "assets":
            t, kind, name = FolderTarget(p.parent.parent), "resources", p.parent.parent.name
            preferred_ns = p.name
        else:
            raise UserError("Esta carpeta no parece un resource pack (falta pack.mcmeta) "
                            "ni un proyecto de mod (falta src/main/resources).")
    namespaces = t.names()
    for s in suggested:
        if s not in namespaces:
            namespaces.append(s)
    saved = load_config().get("namespaces", {}).get(str(p))
    # Packs default to "minecraft" so /playsound <name> works without a
    # prefix, unless the pack already keeps its sounds in another namespace.
    with_sounds = [n for n in namespaces
                   if n not in ("minecraft", "realms") and t.read(f"assets/{n}/sounds.json") is not None]
    default_ns = (preferred_ns or saved
                  or next(iter(suggested), None)
                  or next(iter(with_sounds), None)
                  or "minecraft")
    info = {
        "path": str(p), "kind": kind, "name": name,
        "root": str(getattr(t, "root", p)),
        "namespaces": namespaces or ["minecraft"], "namespace": default_ns,
    }
    if generated and generated.is_dir():
        info["generated"] = str(generated)
        info["project"] = str(project_root)
    return t, info


def find_language_provider(project):
    """The datagen class that writes the mod's translations, if any."""
    src = Path(project) / "src"
    for f in src.rglob("*.java") if src.is_dir() else []:
        if "build" in f.parts:
            continue
        try:
            text = f.read_text("utf-8", "replace")
        except OSError:
            continue
        if re.search(r"extends\s+FabricLanguageProvider\b", text):
            return f
    return None


def datagen_lang(info, ns):
    """For a mod that generates its translations, where the subtitle must go.

    Writing a lang file into src/main/resources would shadow the generated
    one (same path on the classpath), so subtitles go into the generated
    en_us.json instead, and the user is shown the line for the provider.
    """
    if not info.get("generated"):
        return None
    lang = Path(info["generated"]) / "assets" / ns / "lang" / "en_us.json"
    provider = find_language_provider(info["project"])
    if not lang.is_file() and not provider:
        return None
    return {"lang": lang, "provider": provider}


def update_generated_lang(path, key, value):
    """Set or remove one key, keeping datagen's sorted, 2-space format."""
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text("utf-8-sig"))
        except ValueError:
            raise UserError(f"{path.name} generado tiene JSON inválido.")
    if value is None:
        if key not in data:
            return
        data.pop(key)
    else:
        data[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                    "utf-8", newline="\n")


def java_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def read_json(target, rel):
    raw = target.read(rel)
    if raw is None:
        return {}
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        raise UserError(f"{rel} tiene JSON inválido; corrígelo antes de continuar.")


def dump_json(data):
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def sound_file_rel(sound_name, namespace):
    ns, _, path = sound_name.rpartition(":")
    return f"assets/{ns or namespace}/sounds/{path}.ogg"


def map_rel(ogg_rel):
    """assets/ns/sounds/a/b.ogg -> assets/ns/audio_maps/a/b.json (véase format.md de audio-framework)."""
    m = re.fullmatch(r"assets/([^/]+)/sounds/(.+)\.ogg", ogg_rel)
    return f"assets/{m.group(1)}/audio_maps/{m.group(2)}.json" if m else None


def entry_files(entry, namespace):
    """Los .ogg que usa una entrada de sounds.json; se omiten las referencias a otros eventos."""
    out = []
    for s in entry.get("sounds", []) if isinstance(entry, dict) else []:
        if isinstance(s, dict) and s.get("type") == "event":
            continue
        name = s if isinstance(s, str) else s.get("name", "")
        if name:
            out.append(sound_file_rel(name, namespace))
    return out


def exclusive_files(sounds, event, namespace):
    """Los .ogg que solo usa `event`: los únicos que pueden borrarse con él."""
    used = {rel for name, entry in sounds.items() if name != event for rel in entry_files(entry, namespace)}
    return [rel for rel in dict.fromkeys(entry_files(sounds.get(event, {}), namespace)) if rel not in used]


def list_sounds(target, namespace):
    sounds = read_json(target, f"assets/{namespace}/sounds.json")
    maps = target.files("assets/")
    out = []
    for event, entry in sounds.items():
        if not isinstance(entry, dict):
            continue
        files = []
        for s in entry.get("sounds", []):
            if isinstance(s, dict) and s.get("type") == "event":
                continue
            files.append({"name": s if isinstance(s, str) else s.get("name", ""),
                          "stream": isinstance(s, dict) and bool(s.get("stream"))})
        out.append({"event": event, "files": files, "subtitle": entry.get("subtitle"),
                    "maps": sum(map_rel(rel) in maps for rel in exclusive_files(sounds, event, namespace))})
    out.sort(key=lambda e: e["event"])
    return out


def create_pack(data):
    parent = Path(str(data.get("dir", "")))
    name = re.sub(r'[<>:"/\\|?*]', "", str(data.get("name", "")).strip())
    if not parent.is_dir():
        raise UserError("Elige una carpeta válida donde crear el pack.")
    if not name:
        raise UserError("Ponle un nombre al pack.")
    dest = parent / name
    if dest.exists():
        raise UserError("Ya existe algo con ese nombre ahí.")
    dest.mkdir()
    meta = json.loads(json.dumps(PACK_MCMETA))
    meta["pack"]["description"] = str(data.get("description", "")).strip() or f"{name} — sonidos"
    (dest / "pack.mcmeta").write_bytes(dump_json(meta))
    ns = str(data.get("namespace", "")).strip().lower()
    if ns and NAMESPACE_RE.match(ns):
        (dest / "assets" / ns).mkdir(parents=True)
    remember_target(str(dest), ns or None)
    return str(dest)


def detected_packs():
    """Resource packs in known launcher instances."""
    appdata = Path(os.environ.get("APPDATA", ""))
    home = Path.home()
    sources = [("Minecraft", appdata / ".minecraft" / "resourcepacks")]
    for base in (appdata / "PrismLauncher" / "instances", appdata / "MultiMC" / "instances"):
        if base.is_dir():
            for inst in sorted(base.iterdir()):
                for sub in ("minecraft", ".minecraft"):
                    rp = inst / sub / "resourcepacks"
                    if rp.is_dir():
                        sources.append((inst.name, rp))
    for base in (home / "curseforge" / "minecraft" / "Instances",
                 appdata / "ModrinthApp" / "profiles", appdata / "com.modrinth.theseus" / "profiles"):
        if base.is_dir():
            for inst in sorted(base.iterdir()):
                rp = inst / "resourcepacks"
                if rp.is_dir():
                    sources.append((inst.name, rp))
    groups = []
    for label, rp in sources:
        if not rp.is_dir():
            continue
        packs = []
        for item in sorted(rp.iterdir(), key=lambda x: x.name.lower()):
            if item.is_dir() and (item / "pack.mcmeta").is_file():
                packs.append({"path": str(item), "name": item.name, "kind": "pack"})
            elif item.suffix.lower() == ".zip":
                packs.append({"path": str(item), "name": item.stem, "kind": "zip"})
        groups.append({"label": label, "dir": str(rp), "packs": packs})
    return groups


def describe_recent(path):
    p = Path(path)
    if p.suffix.lower() == ".zip":
        kind = "zip"
    else:
        kind = "pack" if (p / "pack.mcmeta").is_file() else "mod" if (
            (p / "src").is_dir() or any(p.glob("*/src/main/resources"))) else "resources"
    return {"path": path, "name": p.stem if kind == "zip" else p.name, "kind": kind}


DIALOGS = {
    "folder": "Elija la carpeta del resource pack o del proyecto del mod",
    "parent": "¿Dónde crear el pack nuevo?",
    "zip": "Elija un resource pack .zip",
    "audio": "Elija un audio",
    "map": "Elija un mapa de audio",
    "save": "Guardar el mapa de audio",
}


def native_dialog(kind, initial=None, name=None):
    import tkinter as tk
    from tkinter import filedialog
    if kind not in DIALOGS:
        raise UserError("Diálogo desconocido.")
    with dialog_lock:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        root.update()
        try:
            opts = {"parent": root, "title": DIALOGS[kind]}
            if initial and Path(initial).is_dir():
                opts["initialdir"] = initial
            if kind in ("folder", "parent"):
                path = filedialog.askdirectory(**opts)
            elif kind == "save":
                path = filedialog.asksaveasfilename(defaultextension=".json", initialfile=name or "mapa.json",
                                                    filetypes=[("Mapa de audio", "*.json")], **opts)
            else:
                types = {"zip": [("Resource pack", "*.zip")], "audio": [("Audio", "*.ogg *.wav")],
                         "map": [("Mapa de audio", "*.json")]}[kind]
                path = filedialog.askopenfilename(filetypes=types, **opts)
        finally:
            root.destroy()
    return str(Path(path)) if path else None
