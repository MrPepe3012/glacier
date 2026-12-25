// Zoom y desplazamiento de la línea de tiempo: aritmética pura, igual que view.rs del editor original.
export const MIN_MS_PER_PX = 0.125; // ocho píxeles por milisegundo
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export class View {
  constructor(start = 0, msPerPx = 10) { this.start = start; this.msPerPx = msPerPx; }
  static fit(duration, width) { const v = new View(0, duration / Math.max(1, width)); v.clamp(duration, width); return v; }
  x(ms) { return (ms - this.start) / this.msPerPx; }
  ms(x) { return this.start + x * this.msPerPx; }
  zoom(anchor, factor, duration, width) {
    if (!(factor > 0) || !isFinite(factor)) return;
    const at = this.ms(anchor);
    this.msPerPx /= factor; this.clampZoom(duration, width);
    this.start = at - anchor * this.msPerPx; this.clamp(duration, width);
  }
  pan(dx, duration, width) { this.start -= dx * this.msPerPx; this.clamp(duration, width); }
  reveal(ms, margin, duration, width) {
    const m = margin * this.msPerPx;
    if (ms < this.start + m) this.start = ms - m;
    else if (ms > this.ms(width) - m) this.start = ms + m - width * this.msPerPx;
    this.clamp(duration, width);
  }
  follow(ms, duration, width) {
    if (ms > this.ms(width) - 24 * this.msPerPx || ms < this.start) { this.start = ms - width * this.msPerPx * 0.2; this.clamp(duration, width); }
  }
  clampZoom(duration, width) { this.msPerPx = clamp(this.msPerPx, MIN_MS_PER_PX, Math.max(MIN_MS_PER_PX, duration / Math.max(1, width))); }
  clamp(duration, width) { this.clampZoom(duration, width); this.start = clamp(this.start, 0, Math.max(0, duration - width * this.msPerPx)); }
}

const STEPS = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 15000, 30000, 60000, 120000, 300000, 600000, 900000, 1800000, 3600000];
export const tickStep = (msPerPx, minPx) => STEPS.find((s) => s / msPerPx >= minPx) ?? 3600000;

export function formatTime(ms, millis = true) {
  const t = Math.round(Math.max(0, ms)), two = (n) => String(n).padStart(2, "0");
  return `${Math.floor(t / 60000)}:${two(Math.floor(t / 1000) % 60)}` + (millis ? `.${String(t % 1000).padStart(3, "0")}` : "");
}

/** Onda mínima/máxima por milisegundo, con niveles cada vez más gruesos para dibujar cualquier zoom sin recorrerlo todo. */
export class Waveform {
  constructor(buffer) {
    this.levels = [new Int16Array(buffer)];
    while (this.levels.at(-1).length > 8) {
      const last = this.levels.at(-1), n = Math.ceil(last.length / 8), next = new Int16Array(n * 2);
      for (let i = 0; i < n; i++) {
        let lo = 32767, hi = -32768;
        for (let j = i * 8; j < Math.min(last.length, i * 8 + 8); j += 2) { if (last[j] < lo) lo = last[j]; if (last[j + 1] > hi) hi = last[j + 1]; }
        next[i * 2] = lo; next[i * 2 + 1] = hi;
      }
      this.levels.push(next);
    }
  }
  /** [mínimo, máximo] entre -1 y 1 para el tramo [from, to), o null fuera del audio. */
  range(from, to) {
    let level = 0, bin = 1;
    while (level + 1 < this.levels.length && bin * 4 <= to - from) { level++; bin *= 4; }
    const data = this.levels[level], first = Math.floor(Math.max(0, from) / bin), last = Math.min(data.length / 2, Math.max(first + 1, Math.ceil(to / bin)));
    if (to <= 0 || first >= data.length / 2) return null;
    let lo = 32767, hi = -32768;
    for (let i = first; i < last; i++) { if (data[i * 2] < lo) lo = data[i * 2]; if (data[i * 2 + 1] > hi) hi = data[i * 2 + 1]; }
    return [lo / 32768, hi / 32767];
  }
}

/** Intensidad en una posición: interpolación lineal, como la calcula la API de Fabric. */
export function intensityAt(intensity, duration, ms) {
  if (!intensity?.values.length || !(ms >= 0) || ms > duration) return null;
  const s = ms / intensity.stepMs, i = Math.floor(s), v = intensity.values, last = v.length - 1;
  return i >= last ? v[last] : v[i] + (v[i + 1] - v[i]) * (s - i);
}
