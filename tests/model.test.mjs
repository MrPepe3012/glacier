import assert from "node:assert/strict";
import test from "node:test";
import { Model, IDENTIFIER, LABEL, explain } from "../tools/mapas/web/model.js";
import { MIN_MS_PER_PX, View, Waveform, formatTime, intensityAt, tickStep } from "../tools/mapas/web/view.js";

const analysis = (over = {}) => ({ sha256: "a", durationMs: 1000, intensity: { stepMs: 20, values: [0, 1] },
  onsets: [{ timeMs: 99.5, strength: 0.12345 }, { timeMs: 500, strength: 1 }], ...over });
const fresh = () => { const m = new Model(); m.attach(analysis(), { sound: "a:b", resource: "a:b" }); return m; };
const times = (m) => m.doc.events.map((e) => e.timeMs);

test("los eventos quedan ordenados y los simultáneos conservan su orden", () => {
  const m = fresh();
  m.add(500, "uno"); m.add(100, "dos"); m.add(500, "tres"); m.add(5000, "fin"); m.add(-3, "ini");
  assert.deepEqual(m.doc.events.map((e) => e.type), ["ini", "dos", "uno", "tres", "fin"]);
  assert.deepEqual(times(m), [0, 100, 500, 500, 1000]);
  assert.throws(() => m.add(1, "Mal"));
  assert.throws(() => m.add(1, "bien", 1.1));
  assert.equal(m.doc.events.length, 5);
});

test("la selección sigue al evento que se mueve", () => {
  const m = fresh();
  m.add(100); m.add(300); m.add(200);
  assert.equal(m.edit(1, { timeMs: 900 }), 2);
  assert.deepEqual(m.selection, { kind: "event", i: 2 });
});

test("un arrastre es un paso y un gesto sin cambios no es ninguno", () => {
  const m = fresh();
  m.add(100);
  m.begin(); let i = 0; for (const t of [200, 300, 400]) i = m.edit(i, { timeMs: t }); m.end();
  m.begin(); m.end();
  assert.equal(m.past.length, 2);
  m.undo(); assert.deepEqual(times(m), [100]);
  m.redo(); assert.deepEqual(times(m), [400]);
  m.undo(); m.add(7); assert.equal(m.redo(), false);
});

test("se recuerdan 200 pasos", () => {
  const m = fresh();
  for (let i = 0; i < 250; i++) m.add(i);
  let n = 0; while (m.undo()) n++;
  assert.equal(n, 200);
  assert.equal(m.doc.events.length, 50);
});

test("aceptar sugerencias redondea, no duplica y es un paso", () => {
  const m = fresh();
  m.add(505, "bell"); m.add(500, "otra");
  assert.equal(m.acceptAll(0), 1);
  assert.deepEqual(m.doc.events[0], { timeMs: 100, type: "bell", strength: 0.123 });
  assert.equal(m.acceptAll(0), 0);
  m.undo(); assert.equal(m.doc.events.length, 2);
  assert.equal(m.acceptAll(0.5), 0);
});

test("abrir no altera un mapa; reanalizar conserva sus eventos y avisa", () => {
  const m = new Model(), map = { sound: "a:b", resource: "a:b", sha256: "vieja", durationMs: 2000, intensity: null, events: [{ timeMs: 1500, type: "x", strength: 1 }] };
  m.open(map); m.attach(analysis());
  assert.deepEqual(m.doc, map);
  assert.equal(m.dirty, false); assert.equal(m.differs, true); assert.deepEqual(m.suggestions, []);
  assert.deepEqual(m.reanalyze(analysis()), { changed: true, kept: 1, beyond: 1 });
  assert.equal(m.dirty, true); assert.equal(m.differs, false);
  assert.match(explain(m.problems()[0], m.doc), /evento 1.*después del final/);
});

test("reglas de nombres iguales a las del formato", () => {
  for (const ok of ["a:b", "a.b:c/d-e"]) assert.ok(IDENTIFIER.test(ok), ok);
  for (const no of ["a", ":b", "a:", "a/b:c", "a:b:c", "A:b", "a:" + "x".repeat(255)]) assert.ok(!IDENTIFIER.test(no), no);
  assert.ok(LABEL.test("a:b/c.d")); assert.ok(!LABEL.test("_a")); assert.ok(!LABEL.test("a".repeat(65)));
});

test("el zoom mantiene el punto bajo el cursor y respeta sus límites", () => {
  const v = View.fit(60000, 1000);
  assert.equal(v.msPerPx, 60);
  const at = v.ms(300); v.zoom(300, 4, 60000, 1000);
  assert.ok(Math.abs(v.ms(300) - at) < 1e-9);
  v.zoom(300, 1e9, 60000, 1000); assert.equal(v.msPerPx, MIN_MS_PER_PX);
  v.zoom(0, 1e-9, 60000, 1000); assert.deepEqual([v.start, v.msPerPx], [0, 60]);
  v.zoom(0, 4, 60000, 1000); v.pan(-1e9, 60000, 1000); assert.equal(v.ms(1000), 60000);
  v.reveal(0, 48, 60000, 1000); assert.equal(v.start, 0);
});

test("onda, intensidad y tiempos", () => {
  const data = new Int16Array(2000); data[1001] = 32767; data[1000] = -32768;
  const w = new Waveform(data.buffer);
  assert.deepEqual(w.range(500, 501), [-1, 1]);
  assert.deepEqual(w.range(0, 1000), [-1, 1]);
  assert.equal(w.range(1000, 1001), null);
  assert.equal(intensityAt({ stepMs: 20, values: [0, 1] }, 40, 10), 0.5);
  assert.equal(intensityAt({ stepMs: 20, values: [0, 1] }, 40, 40), 1);
  assert.equal(intensityAt({ stepMs: 20, values: [0, 1] }, 40, 41), null);
  assert.equal(formatTime(61005), "1:01.005");
  assert.equal(tickStep(10, 90), 1000);
});
