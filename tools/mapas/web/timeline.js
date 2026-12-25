// Línea de tiempo: regla, carril de eventos, onda e intensidad, con los gestos del editor original.
import { formatTime, intensityAt, tickStep } from "./view.js";

const RULER = 26, LANE = 50, HIT = 7;

/** Un color estable por etiqueta. */
export function labelColor(label, dark) {
  let h = 2166136261;
  for (const c of label) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;
  return `hsl(${h % 360} ${dark ? "75% 72%" : "70% 36%"})`;
}

export class Timeline {
  /** `ed` reúne modelo, vista y acciones: { model, view, wave, act(fn), seek(ms), scrub(ms), changed(), menu(x, y, items), playing() } */
  constructor(canvas, ed) {
    this.cv = canvas; this.ctx = canvas.getContext("2d"); this.ed = ed;
    this.w = 1; this.h = 1; this.drag = null; this.hover = null; this.queued = false;
    this.dark = matchMedia("(prefers-color-scheme: dark)");
    this.dark.addEventListener("change", () => { this.colors = null; this.draw(); });
    new ResizeObserver(() => this.resize()).observe(canvas);
    canvas.addEventListener("pointerdown", (e) => this.down(e));
    canvas.addEventListener("pointermove", (e) => this.move(e));
    canvas.addEventListener("pointerup", (e) => this.up(e));
    canvas.addEventListener("pointercancel", (e) => this.up(e));
    canvas.addEventListener("pointerleave", () => { this.hover = null; this.draw(); });
    canvas.addEventListener("dblclick", (e) => this.double(e));
    canvas.addEventListener("contextmenu", (e) => this.context(e));
    canvas.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
  }
  css(name) { this.colors ??= {}; return this.colors[name] ??= getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  resize() {
    const r = this.cv.getBoundingClientRect(), d = devicePixelRatio || 1;
    if (!r.width || !r.height) return; // oculto
    this.w = r.width; this.h = r.height;
    this.cv.width = Math.round(r.width * d); this.cv.height = Math.round(r.height * d);
    this.ed.view.clamp(this.ed.model.duration, this.w); this.paint();
  }
  draw() { if (!this.queued) { this.queued = true; requestAnimationFrame(() => { this.queued = false; this.paint(); }); } }

  // ---- gestos
  hit(x) {
    const { model: m, view: v } = this.ed;
    const near = (list) => {
      let best = -1, d = HIT;
      const [a, b] = this.span(list, x - HIT - 1, x + HIT + 1);
      for (let i = a; i < b; i++) { const k = Math.abs(v.x(list[i].timeMs) - x); if (k < d) { d = k; best = i; } }
      return best;
    };
    let i = near(m.doc.events);
    if (i >= 0) return { kind: "event", i };
    i = near(m.suggestions);
    return i >= 0 ? { kind: "suggestion", i } : null;
  }
  down(e) {
    const { model: m } = this.ed;
    if (!m.doc || (e.button !== 0 && e.button !== 1)) return;
    e.preventDefault(); this.cv.focus(); this.cv.setPointerCapture(e.pointerId);
    if (e.button === 1) { this.drag = { kind: "pan", x: e.offsetX }; return; }
    const hit = this.hit(e.offsetX);
    this.drag = { kind: hit?.kind === "event" && e.offsetY >= RULER ? "event" : "scrub", hit, x: e.offsetX, moved: false };
  }
  move(e) {
    const { model: m, view: v } = this.ed;
    if (!m.doc) return;
    this.hover = e.offsetX;
    const d = this.drag;
    if (!d) this.cv.style.cursor = this.hit(e.offsetX) && e.offsetY >= RULER ? "pointer" : "default";
    else if (d.kind === "pan") { v.pan(e.offsetX - d.x, m.duration, this.w); d.x = e.offsetX; }
    else {
      if (!d.moved && Math.abs(e.offsetX - d.x) < 4) return;
      if (!d.moved) { d.moved = true; if (d.kind === "event") { m.selection = d.hit; m.begin(); } }
      if (d.kind === "event") { d.hit = { kind: "event", i: m.edit(d.hit.i, { timeMs: v.ms(e.offsetX) }) }; this.ed.dragged(); }
      else this.ed.scrub(v.ms(e.offsetX));
    }
    this.draw();
  }
  up(e) {
    const d = this.drag, { model: m, view: v } = this.ed;
    this.drag = null;
    if (!d || d.kind === "pan") return;
    if (d.moved) { m.end(); if (d.kind === "scrub") this.ed.seek(v.ms(e.offsetX)); }
    else { m.selection = d.hit; if (!d.hit) this.ed.seek(v.ms(e.offsetX)); }
    this.ed.changed();
  }
  double(e) {
    const { model: m, view: v } = this.ed;
    if (!m.doc) return;
    const hit = this.hit(e.offsetX);
    if (hit?.kind === "suggestion") this.ed.act(() => m.accept(hit.i));
    else if (!hit && e.offsetY >= RULER) this.ed.act(() => m.add(v.ms(e.offsetX)));
  }
  context(e) {
    e.preventDefault();
    const { model: m, view: v } = this.ed;
    if (!m.doc) return;
    const hit = this.hit(e.offsetX), ms = v.ms(e.offsetX);
    const first = hit?.kind === "event" ? ["Eliminar evento", () => this.ed.act(() => m.remove(hit.i))]
      : hit ? [`Aceptar como «${m.label}»`, () => this.ed.act(() => m.accept(hit.i))]
      : [`Añadir «${m.label}» aquí`, () => this.ed.act(() => m.add(ms))];
    if (hit) { m.selection = hit; this.ed.changed(); }
    this.ed.menu(e.clientX, e.clientY, [first, ["Mover el cursor aquí", () => this.ed.seek(ms)]]);
  }
  wheel(e) {
    const { model: m, view: v } = this.ed;
    if (!m.doc) return;
    e.preventDefault();
    const unit = e.deltaMode === 1 ? 33 : 1;
    if (!e.ctrlKey && (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY))) v.pan(-(e.deltaX || e.deltaY) * unit, m.duration, this.w);
    else v.zoom(e.offsetX, Math.exp(-e.deltaY * unit * (e.ctrlKey ? 0.01 : 0.002)), m.duration, this.w);
    this.draw();
  }

  // ---- dibujo
  paint() {
    const { ctx: c, w, h } = this, { model: m, view: v } = this.ed, d = this.cv.width / w;
    c.setTransform(d, 0, 0, d, 0, 0);
    c.fillStyle = this.css("--lane"); c.fillRect(0, 0, w, h);
    c.fillStyle = this.css("--panel-2"); c.fillRect(0, 0, w, RULER);
    if (!m.doc) return;
    const laneEnd = RULER + LANE, intH = Math.min(130, Math.max(40, (h - laneEnd) * 0.38)), waveEnd = h - intH;
    const end = v.x(m.duration);
    if (end < w) { c.fillStyle = this.css("--panel-2"); c.fillRect(Math.max(0, end), RULER, w, h); }
    this.ruler(laneEnd);
    this.waveform(laneEnd, waveEnd);
    this.intensity(waveEnd + 6, h - 6);
    c.fillStyle = this.css("--line");
    c.fillRect(0, laneEnd, w, 1); c.fillRect(0, waveEnd, w, 1);
    this.markers(laneEnd);

    const x = v.x(m.playhead);
    if (x >= 0 && x <= w) {
      c.fillStyle = this.css("--playhead"); c.fillRect(x - 0.75, 0, 1.5, h);
      c.beginPath(); c.moveTo(x - 6, 0); c.lineTo(x + 6, 0); c.lineTo(x, 11); c.fill();
    }
    if (this.hover !== null) {
      const ms = v.ms(this.hover);
      if (ms >= 0 && ms <= m.duration) {
        c.fillStyle = this.css("--faint"); c.globalAlpha = 0.5; c.fillRect(this.hover, RULER, 1, h); c.globalAlpha = 1;
        const value = intensityAt(m.doc.intensity, m.duration, ms);
        const text = formatTime(ms) + (value === null ? "" : `  intensidad ${value.toFixed(3)}`);
        c.font = '12px "Cascadia Mono", Consolas, monospace';
        const tw = c.measureText(text).width;
        c.fillStyle = this.css("--panel-2"); c.fillRect(w - tw - 20, 0, tw + 20, RULER);
        c.fillStyle = this.css("--text"); c.textAlign = "right"; c.textBaseline = "middle"; c.fillText(text, w - 8, RULER / 2); c.textAlign = "left";
      }
    }
  }
  ruler(laneEnd) {
    const { ctx: c, w, h } = this, { model: m, view: v } = this.ed;
    const major = tickStep(v.msPerPx, 90), minor = major / 5, end = Math.min(v.ms(w), m.duration);
    c.fillStyle = this.css("--faint");
    if (minor / v.msPerPx >= 8) for (let t = Math.floor(v.start / minor) * minor; t <= end; t += minor) c.fillRect(v.x(t), RULER - 5, 1, 5);
    c.font = '11px "Cascadia Mono", Consolas, monospace'; c.textBaseline = "top";
    for (let t = Math.floor(v.start / major) * major; t <= end; t += major) {
      const x = v.x(t);
      c.fillStyle = this.css("--muted"); c.fillRect(x, RULER - 11, 1, 11); c.fillText(formatTime(t, major < 1000), x + 4, 3);
      c.fillStyle = this.css("--line"); c.fillRect(x, RULER, 1, h);
    }
  }
  message(text, y) {
    const c = this.ctx;
    c.font = '13px "Segoe UI", sans-serif'; c.fillStyle = this.css("--muted"); c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText(text, this.w / 2, y); c.textAlign = "left";
  }
  waveform(top, bottom) {
    const { ctx: c, w } = this, { view: v, wave } = this.ed, mid = (top + bottom) / 2, half = (bottom - top) / 2 - 6;
    if (!wave) return this.message("Abra el audio de este mapa para ver su onda.", mid);
    c.fillStyle = this.css("--accent"); c.globalAlpha = 0.75;
    for (let x = 0; x < w; x++) {
      const r = wave.range(v.ms(x), v.ms(x + 1));
      if (!r) continue;
      const y = mid - r[1] * half; c.fillRect(x, y, 1, Math.max(1, mid - r[0] * half - y));
    }
    c.globalAlpha = 1;
  }
  intensity(top, bottom) {
    const { ctx: c, w } = this, { model: m, view: v } = this.ed, data = m.doc.intensity, y = (n) => bottom - n * (bottom - top);
    if (!data) return this.message("Este mapa no tiene curva de intensidad, solo eventos.", (top + bottom) / 2);
    c.beginPath();
    let last = 0;
    for (let x = 0; x <= w; x++) {
      const n = intensityAt(data, m.duration, v.ms(x));
      if (n === null) break;
      if (x) c.lineTo(x, y(n)); else c.moveTo(x, y(n));
      last = x;
    }
    const color = this.css("--intensity");
    c.strokeStyle = color; c.lineWidth = 1.5; c.stroke();
    c.lineTo(last, bottom); c.lineTo(0, bottom); c.fillStyle = color; c.globalAlpha = 0.2; c.fill(); c.globalAlpha = 1;
    if (data.stepMs / v.msPerPx >= 8) {
      for (let k = Math.max(0, Math.floor(v.start / data.stepMs)); k < data.values.length; k++) {
        const x = v.x(k * data.stepMs); if (x > w) break;
        c.beginPath(); c.arc(x, y(data.values[k]), 2.5, 0, 7); c.fill();
      }
    }
  }
  /** Con miles de marcadores solo se dibuja uno por columna de píxeles: el resto quedaría debajo. */
  markers(laneEnd) {
    const { ctx: c, w, h } = this, { model: m, view: v } = this.ed, sel = m.selection;
    const y = (s) => RULER + 9 + (LANE - 18) * (1 - s);
    const diamond = (x, cy, r) => { c.moveTo(x, cy - r); c.lineTo(x + r, cy); c.lineTo(x, cy + r); c.lineTo(x - r, cy); c.closePath(); };
    const visible = (list) => { const [a, b] = this.span(list), out = []; for (let i = a; i < b; i++) out.push(i); return out; };

    const chosen = sel?.kind === "suggestion" ? sel.i : -1;
    let last = -1e9;
    const dense = visible(m.suggestions).filter((i) => { const x = v.x(m.suggestions[i].timeMs); if (x - last < 3 || i === chosen) return false; last = x; return true; });
    const suggestions = (list, color, alpha, r) => {
      c.strokeStyle = color; c.globalAlpha = alpha; c.lineWidth = 1.5; c.beginPath();
      for (const i of list) diamond(v.x(m.suggestions[i].timeMs), y(m.suggestions[i].strength), r);
      c.stroke();
      // Las guías verticales solo ayudan si están separadas.
      if (list.length > 200) return;
      c.lineWidth = 1; c.setLineDash([3, 5]); c.beginPath();
      for (const i of list) { const x = v.x(m.suggestions[i].timeMs); c.moveTo(x, laneEnd); c.lineTo(x, h); }
      c.stroke(); c.setLineDash([]);
    };
    suggestions(dense, this.css("--muted"), 0.8, 4.5);
    if (chosen >= 0) suggestions([chosen], this.css("--selected"), 1, 6);
    c.globalAlpha = 1; c.font = '12px "Segoe UI", sans-serif'; c.textBaseline = "middle";

    const ev = m.doc.events, on = sel?.kind === "event" ? sel.i : -1, groups = new Map(), names = [];
    let column = -1, labelEnd = -1e9;
    const seen = visible(ev), foot = seen.length > w / 8 ? LANE : h; // muy juntos, se quedan en su carril y dejan ver la onda
    for (const i of seen) {
      const e = ev[i], x = v.x(e.timeMs);
      if (i === on || Math.round(x) === column) continue;
      column = Math.round(x);
      if (!groups.has(e.type)) groups.set(e.type, []);
      groups.get(e.type).push([x, y(e.strength)]);
      if (x >= labelEnd + 4) { names.push([e.type, x + 8, y(e.strength)]); labelEnd = x + 8 + this.textWidth(e.type); }
    }
    for (const [type, points] of groups) {
      c.fillStyle = labelColor(type, this.dark.matches); c.beginPath();
      for (const [x, cy] of points) { c.rect(x - 0.75, RULER, 1.5, foot); diamond(x, cy, 5); }
      c.fill();
    }
    for (const [type, x, cy] of names) { c.fillStyle = labelColor(type, this.dark.matches); c.fillText(type, x, cy); }
    if (ev[on]) {
      const e = ev[on], x = v.x(e.timeMs), cy = y(e.strength);
      c.fillStyle = labelColor(e.type, this.dark.matches); c.fillRect(x - 1.25, RULER, 2.5, h);
      c.beginPath(); diamond(x, cy, 7); c.fill(); c.strokeStyle = this.css("--text"); c.lineWidth = 2; c.stroke();
      c.fillText(e.type, x + 11, cy);
    }
  }
  textWidth(text) { this.widths ??= new Map(); if (!this.widths.has(text)) this.widths.set(text, this.ctx.measureText(text).width); return this.widths.get(text); }
  /** Índices [desde, hasta) de una lista ordenada por tiempo que caen a la vista. */
  span(list, x0 = -10, x1 = this.w + 10) {
    const { view: v } = this.ed;
    const find = (ms) => { let a = 0, b = list.length; while (a < b) { const k = (a + b) >> 1; if (list[k].timeMs < ms) a = k + 1; else b = k; } return a; };
    return [find(v.ms(x0)), find(v.ms(x1))];
  }
}
