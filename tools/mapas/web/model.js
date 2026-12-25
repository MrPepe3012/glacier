// Todo lo que el editor sabe y hace, sin dibujar nada. Traduce edit.rs y gui/model.rs del editor original.
const HISTORY = 200;
export const LABEL = /^[a-z0-9][a-z0-9_.:/-]{0,63}$/;
export const IDENTIFIER = /^(?=.{1,256}$)[a-z0-9_.-]+:[a-z0-9_.\/-]+$/;
export const MAX_EVENTS = 100000;
export const LABEL_HELP = "La etiqueta admite minúsculas, números y _ . : / -, debe empezar por letra o número y no superar 64 caracteres.";

/** Índice del primer evento posterior a `ms`: los simultáneos conservan el orden en que se añadieron. */
function after(events, ms) {
  let lo = 0, hi = events.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (events[mid].timeMs <= ms) lo = mid + 1; else hi = mid; }
  return lo;
}

export class Model {
  constructor() {
    this.doc = null; // { sound, resource, sha256, durationMs, intensity, events }
    this.suggestions = [];
    this.audio = null; // último análisis: sha256, durationMs, sampleRate…
    this.label = "bell";
    this.strength = 0.9;
    this.reset();
  }
  reset() { this.past = []; this.future = []; this.gesture = null; this.selection = null; this.playhead = 0; this.dirty = false; }

  get duration() { return this.doc?.durationMs ?? 0; }
  /** El mapa se hizo para otro audio. */
  get differs() { return !!(this.doc && this.audio && this.doc.sha256 !== this.audio.sha256); }

  open(map) { this.doc = structuredClone(map); this.suggestions = []; this.audio = null; this.reset(); }

  /** El primer análisis tras abrir: crea el documento si no lo hay; uno existente nunca cambia, solo recibe sugerencias. */
  attach(analysis, ids) {
    this.audio = analysis;
    if (!this.doc) {
      this.doc = { ...ids, sha256: analysis.sha256, durationMs: analysis.durationMs, intensity: analysis.intensity, events: [] };
      this.reset(); // todavía no hay trabajo que perder
    }
    this.suggestions = this.differs ? [] : analysis.onsets;
  }

  /** Reanalizar adopta el audio abierto, sustituye intensidad y sugerencias y conserva todos los eventos. */
  reanalyze(analysis) {
    const changed = this.doc.sha256 !== analysis.sha256;
    this.audio = analysis;
    Object.assign(this.doc, { sha256: analysis.sha256, durationMs: analysis.durationMs, intensity: analysis.intensity });
    this.suggestions = analysis.onsets;
    if (this.selection?.kind === "suggestion") this.selection = null;
    this.playhead = Math.min(this.playhead, this.duration);
    this.dirty = true;
    return { changed, kept: this.doc.events.length, beyond: this.doc.events.filter((e) => e.timeMs > this.duration).length };
  }

  // ---- historial
  commit(before) {
    if (this.gesture === null) { this.past.push(before); if (this.past.length > HISTORY) this.past.shift(); this.future = []; }
    else if (!this.gesture.saved) { this.past.push(this.gesture.before); if (this.past.length > HISTORY) this.past.shift(); this.future = []; this.gesture.saved = true; }
    this.dirty = true;
  }
  /** Un gesto (arrastrar) se deshace como un solo paso. */
  begin() { this.gesture = { before: this.doc.events.slice(), saved: false }; }
  end() { this.gesture = null; }
  undo() { return this.swap(this.past, this.future); }
  redo() { return this.swap(this.future, this.past); }
  swap(from, to) {
    this.gesture = null;
    if (!from.length) return false;
    to.push(this.doc.events); this.doc.events = from.pop();
    this.selection = null; this.dirty = true;
    return true;
  }

  // ---- edición (los eventos son inmutables: cada cambio crea otra lista)
  time(ms) { return Math.min(this.duration, Math.max(0, Math.round(ms))); }
  check(label, strength) {
    if (!LABEL.test(label)) throw new Error(LABEL_HELP);
    if (!(strength >= 0 && strength <= 1)) throw new Error("La fuerza debe estar entre 0 y 1.");
  }
  insert(events, event) { const i = after(events, event.timeMs); events.splice(i, 0, event); return i; }

  add(ms, label = this.label, strength = this.strength) {
    this.check(label, strength);
    if (this.doc.events.length >= MAX_EVENTS) throw new Error("Un mapa admite 100 000 eventos como máximo.");
    const before = this.doc.events, events = before.slice();
    const i = this.insert(events, { timeMs: this.time(ms), type: label, strength });
    this.doc.events = events; this.commit(before);
    this.selection = { kind: "event", i };
    return i;
  }
  edit(i, change) {
    const old = this.doc.events[i], next = { ...old, ...change };
    next.timeMs = this.time(next.timeMs);
    this.check(next.type, next.strength);
    if (next.timeMs === old.timeMs && next.type === old.type && next.strength === old.strength) return i;
    const before = this.doc.events, events = before.slice();
    events.splice(i, 1);
    const j = this.insert(events, next);
    this.doc.events = events; this.commit(before);
    if (this.selection?.kind === "event" && this.selection.i === i) this.selection = { kind: "event", i: j };
    return j;
  }
  remove(i) {
    if (!this.doc?.events[i]) return false;
    const before = this.doc.events;
    this.doc.events = before.toSpliced(i, 1); this.commit(before);
    this.selection = null;
    return true;
  }
  eventOf(s) { return { timeMs: this.time(Math.floor(s.timeMs + 0.5)), type: this.label, strength: Math.round(s.strength * 1000) / 1000 }; }
  accept(i) { const e = this.eventOf(this.suggestions[i]); return this.add(e.timeMs, e.type, e.strength); }
  /** Acepta todas las suficientemente fuertes que no tengan ya un evento igual a 5 ms o menos. Un solo paso. */
  acceptAll(min, tolerance = 5) {
    this.check(this.label, 1);
    const before = this.doc.events, same = before.filter((e) => e.type === this.label);
    const wanted = this.suggestions.filter((s) => s.strength >= min && !same.some((e) => Math.abs(e.timeMs - s.timeMs) <= tolerance));
    if (before.length + wanted.length > MAX_EVENTS) throw new Error("Un mapa admite 100 000 eventos como máximo.");
    if (!wanted.length) return 0;
    const events = before.slice();
    for (const s of wanted) this.insert(events, this.eventOf(s));
    this.doc.events = events; this.commit(before);
    return wanted.length;
  }
  setId(field, value) { if (this.doc[field] !== value) { this.doc[field] = value; this.dirty = true; } }

  /** Lo que impediría guardar, para mostrarlo mientras se edita. El motor vuelve a comprobarlo todo al guardar. */
  problems() {
    if (!this.doc) return [];
    const out = [];
    for (const f of ["sound", "resource"]) if (!IDENTIFIER.test(this.doc[f])) out.push({ code: "INVALID_IDENTIFIER", path: `/source/${f}` });
    this.doc.events.forEach((e, i) => { if (e.timeMs > this.duration) out.push({ code: "EVENT_TIME_OUT_OF_RANGE", path: `/events/${i}/timeMs` }); });
    return out;
  }
}

export const eventIndex = (p) => { const m = /^\/events\/(\d+)(\/|$)/.exec(p.path); return m ? +m[1] : null; };

/** Qué falla, dónde y qué hacer. */
export function explain(p, doc) {
  const i = eventIndex(p), e = i === null ? null : doc?.events[i];
  const who = e ? `El evento ${i + 1} («${e.type}» en ${e.timeMs} ms)` : i !== null ? `El evento ${i + 1}` : "Un evento";
  const where = p.path ? ` (${p.path})` : "";
  const text = {
    INVALID_IDENTIFIER: `El identificador ${p.path === "/source/sound" ? "del sonido" : "del recurso"} debe tener la forma «namespace:ruta», con minúsculas, números, _ . - y / en la ruta.`,
    EVENT_TIME_OUT_OF_RANGE: `${who} queda después del final del audio. Muévalo o elimínelo.`,
    INVALID_EVENT_TYPE: `${who} tiene una etiqueta no válida. ${LABEL_HELP}`,
    STRENGTH_OUT_OF_RANGE: `${who} tiene una fuerza fuera de 0 a 1.`,
    TOO_MANY_EVENTS: "Un mapa admite 100 000 eventos como máximo.",
    FRAME_COUNT_MISMATCH: "La curva de intensidad no corresponde a la duración del audio. Pulse Reanalizar para reconstruirla.",
    INVALID_SHA256: "La huella del audio no es válida. Analice el audio de nuevo.",
    RESOURCE_MISMATCH: "El mapa pertenece a otro sonido: probablemente se copió o se cambió de nombre.",
    INVALID_JSON: "El archivo no es un JSON válido.",
    FILE_TOO_LARGE: "El archivo supera los 8 MiB que admite un mapa.",
    UNSUPPORTED_VERSION: "Usa una versión del formato que Blizzard Studio no conoce.",
    UNKNOWN_FIELD: `Contiene un campo que el formato no define${where}.`,
    MISSING_FIELD: `Falta un campo obligatorio${where}.`,
    INVALID_TYPE: `Un campo tiene un tipo de dato incorrecto${where}.`,
    EVENTS_UNSORTED: "Los eventos no están en orden cronológico.",
  }[p.code];
  return text || `El mapa no cumple el formato: ${p.code}${where}.`;
}
