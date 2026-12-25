import { $, KIND, api, ask, esc, toast } from "/common.js";
import { LABEL, LABEL_HELP, Model, eventIndex, explain } from "./model.js";
import { Timeline } from "./timeline.js";
import { View, Waveform, formatTime } from "./view.js";

const tell = (msg) => parent.postMessage(msg, location.origin);
const audio = $("audio"), model = new Model();
let target = null; // destino elegido en la lista
let src = null; // origen abierto en el editor
let job = null; // análisis en curso
let pendingTarget = null, serial = 0, saving = false, serverProblems = [];

const ed = {
  model, view: new View(), wave: null,
  /** Ejecuta una edición; si no es válida, la explica y no cambia nada. */
  act(fn) { try { const r = fn(); reveal(); this.changed(); return r; } catch (e) { say(e.message, "error"); } },
  seek(ms) { setPlayhead(ms); if (model.audio) audio.currentTime = model.playhead / 1000; },
  scrub: setPlayhead,
  changed() { serverProblems = []; render(); },
  /** Durante un arrastre basta con redibujar una vez por fotograma. */
  dragged() { if (!this.queued) { this.queued = true; requestAnimationFrame(() => { this.queued = false; if (model.doc) this.changed(); }); } },
  menu: showMenu,
};
const tl = new Timeline($("canvas"), ed);

function setPlayhead(ms) { model.playhead = Math.min(model.duration, Math.max(0, ms)); clock(); tl.draw(); }
function clock() { $("clock").textContent = `${formatTime(model.playhead)} / ${formatTime(model.duration)}`; }
function say(text, level = "") { $("msg").textContent = text; $("foot").className = `foot-bar ${level}`; }
function reveal() {
  const s = model.selection; if (!s) return;
  const o = s.kind === "event" ? model.doc.events[s.i] : model.suggestions[s.i];
  if (o) ed.view.reveal(o.timeMs, 48, model.duration, tl.w);
}

// ================================================================ lista

const STATE = { none: ["Sin mapa", "Crear mapa"], ready: ["Listo", "Editar"], stale: ["Desactualizado", "Revisar"], error: ["Con errores", "Ver"] };

async function loadList(path = target?.path, ns = target?.namespace) {
  if (!path) return;
  const mine = ++serial;
  if (path !== target?.path) $("rows").innerHTML = '<div class="empty">Leyendo sonidos…</div>';
  try {
    const info = await api(`api/list?${new URLSearchParams(ns ? { path, ns } : { path })}`);
    if (mine !== serial) return;
    target = info;
  } catch (e) {
    if (mine === serial) $("rows").innerHTML = `<div class="note err">${esc(e.message)}</div>`;
    return;
  }
  $("tName").textContent = `${target.name} · ${KIND[target.kind]}`; $("tPath").textContent = target.path;
  $("pickBtn").textContent = "Cambiar…"; $("nsBox").hidden = $("tools").hidden = false;
  const all = [...new Set([...target.namespaces, target.namespace])];
  $("ns").innerHTML = all.map((n) => `<option ${n === target.namespace ? "selected" : ""}>${esc(n)}</option>`).join("");
  renderRows();
}
function renderRows() {
  if (!target) return;
  const q = $("search").value.trim().toLowerCase(), list = target.items.filter((i) => i.path.includes(q));
  const done = target.items.filter((i) => i.state === "ready").length;
  $("count").textContent = `${done} de ${target.items.length} con mapa listo`;
  $("rows").innerHTML = list.map((i) => `<div class="row"><div class="p mono" title="${esc(i.path)}">${esc(i.path)}</div>
    <div class="st ${i.state}">${STATE[i.state][0]}${i.state === "ready" || i.state === "stale" ? ` · ${i.events} ${i.events === 1 ? "evento" : "eventos"}` : ""}</div>
    <button class="btn sm ${i.state === "none" ? "" : "ghost"}" data-path="${esc(i.path)}">${STATE[i.state][1]}</button>
    ${i.error ? `<div class="why">${esc(explain(i.error))}</div>` : ""}</div>`).join("")
    || `<div class="empty">${target.items.length ? "Ningún sonido coincide con la búsqueda." : `No hay archivos .ogg en «${esc(target.namespace)}». Añada uno desde Músicas o elija otro namespace.`}</div>`;
}
$("rows").onclick = (e) => { const b = e.target.closest("[data-path]"); if (b) openSource({ target: target.path, ns: target.namespace, path: b.dataset.path }); };
$("search").oninput = renderRows;
$("refresh").onclick = () => loadList();
$("ns").onchange = () => loadList(target.path, $("ns").value);

async function choose(path) { await loadList(path, null); if (target?.path === path) tell({ type: "target", path }); }
$("pickBtn").onclick = async () => {
  $("pickList").innerHTML = '<p class="muted">Buscando packs…</p>'; $("pick").showModal();
  try {
    const s = await api("/api/state");
    const group = (name, list) => list.length ? `<h4>${esc(name)}</h4>` + list.map((p) => `<button data-path="${esc(p.path)}"><span style="flex:1">${esc(p.name)}</span><span class="muted small">${KIND[p.kind]}</span></button>`).join("") : "";
    $("pickList").innerHTML = group("Recientes", s.recents) + s.detected.map((g) => group(g.label, g.packs)).join("");
  } catch (e) { $("pickList").innerHTML = `<div class="note err">${esc(e.message)}</div>`; }
};
$("pick").onclick = async (e) => {
  const b = e.target.closest("button"); if (!b) return;
  let path = b.dataset.path;
  if (b.dataset.kind) path = (await api("/api/pick", { kind: b.dataset.kind }).catch((x) => (toast(x.message), {}))).path;
  if (path || b.id === "pickClose") $("pick").close();
  if (path) choose(path);
};

// ================================================================ abrir y cerrar

async function mayLeave() {
  if (!model.dirty) return true;
  const r = await ask("Hay cambios sin guardar", `El mapa de ${src.title} tiene cambios que se perderán si continúa.`,
    [{ value: "", label: "Seguir editando", kind: "ghost" }, { value: "drop", label: "Descartar", kind: "danger" }, { value: "save", label: "Guardar", kind: "primary" }]);
  return r === "drop" || (r === "save" && await save());
}

function close() {
  stopJob(); audio.pause(); audio.removeAttribute("src"); audio.load();
  model.doc = null; model.audio = null; model.suggestions = []; model.reset(); src = null; ed.wave = null; say("");
  $("editView").hidden = true; $("listView").hidden = false; tell({ type: "dirty", value: false });
  const next = pendingTarget; pendingTarget = null;
  loadList(next ?? target?.path, next ? null : target?.namespace);
}
$("back").onclick = async () => { if (await mayLeave()) close(); };

async function openSource(what) {
  if (src && what.target && src.target === what.target && src.ns === what.ns && src.path === what.path) return;
  if (src && !await mayLeave()) return;
  say("");
  let next;
  try { next = await api("api/open", what); } catch (e) { return toast(e.message); }
  if (next.mapError) {
    const r = await ask("Este mapa no se puede editar", [explain(next.mapError), "Puede crear uno nuevo. El actual solo se sustituirá cuando pulse Guardar."],
      [{ value: "", label: "Cancelar", kind: "ghost" }, { value: "new", label: "Crear uno nuevo", kind: "primary" }]);
    if (!r || next.audioSha === null) { if (r) toast("Abra primero su audio."); return; }
  }
  stopJob(); audio.pause();
  src = next; ed.wave = null; serverProblems = [];
  model.doc = null; model.audio = null; model.suggestions = []; model.reset();
  if (next.map) { model.open(next.map); const w = next.map.intensity?.stepMs; $("sWindow").value = w >= 10 && w <= 25 ? w : 20; }
  else $("sWindow").value = 20;
  $("listView").hidden = true; $("editView").hidden = false;
  $("title").textContent = src.title;
  settingsUi(); tl.resize(); ed.view = View.fit(model.duration, tl.w); say(""); render();
  if (src.audioSha) { setAudio(); analyze("open"); } else say("Abra el audio de este mapa para ver su onda y escucharlo.");
}
function setAudio() { audio.src = `api/audio?token=${src.token}&v=${src.audioSha}`; audio.volume = +$("volume").value; }

async function openLoose(kind) {
  const { path } = await api("/api/pick", { kind }).catch((e) => (toast(e.message), {}));
  if (path) takeFile(kind, path);
}
async function takeFile(kind, path, name) {
  if (kind === "map") return openSource({ map: path, name });
  if (src?.kind === "loose" && !src.audioSha) return attach(path);
  openSource({ audio: path, name });
}
async function attach(path) {
  try { src.audioSha = (await api("api/attach", { token: src.token, audio: path })).audioSha; setAudio(); analyze("open"); } catch (e) { say(e.message, "error"); }
}
$("looseAudio").onclick = () => openLoose("audio");
$("looseMap").onclick = () => openLoose("map");

let dragDepth = 0;
const hasFiles = (e) => e.dataTransfer?.types.includes("Files");
addEventListener("dragenter", (e) => { if (hasFiles(e)) { dragDepth++; document.body.classList.add("drop"); } });
addEventListener("dragleave", (e) => { if (hasFiles(e) && --dragDepth <= 0) { dragDepth = 0; document.body.classList.remove("drop"); } });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", async (e) => {
  e.preventDefault(); dragDepth = 0; document.body.classList.remove("drop");
  // El mapa primero: así el audio se une a él en lugar de reemplazarlo.
  const files = [...(e.dataTransfer?.files || [])].sort((a, b) => b.name.endsWith(".json") - a.name.endsWith(".json")).slice(0, 2);
  try {
    const up = [];
    for (const f of files) up.push(await api(`api/upload?name=${encodeURIComponent(f.name)}`, f, true));
    const map = up.find((u) => u.kind === "map"), sound = up.find((u) => u.kind === "audio");
    // Un .json arrastrado es una copia temporal: se abre su contenido y se guardará donde usted diga.
    if (map) await openSource({ map: map.path, name: map.name, audio: sound?.path, uploaded: true });
    else if (sound) await takeFile("audio", sound.path, sound.name);
  } catch (x) { toast(x.message); }
});

// ================================================================ análisis

const sens = () => 10 ** +$("sSens").value;
function settings() {
  return { windowMs: +$("sWindow").value, suggest: $("sSuggest").checked, sensitivity: Math.min(10, Math.max(0.1, sens())), minStrength: +$("sMin").value,
    minSpacingMs: +$("sGap").value, band: $("sBand").checked ? [+$("sLow").value, +$("sHigh").value] : null };
}
function settingsProblem(s) {
  if (!(Number.isInteger(s.minSpacingMs) && s.minSpacingMs >= 10 && s.minSpacingMs <= 2000)) return "La separación debe estar entre 10 y 2000 ms.";
  if (s.band && !(s.band[0] >= 0 && s.band[1] > s.band[0])) return "La banda debe ir de una frecuencia menor a otra mayor.";
}
function settingsUi() {
  $("sWindow").nextElementSibling.value = $("sWindow").value; $("sSens").nextElementSibling.value = sens().toFixed(1); $("sMin").nextElementSibling.value = (+$("sMin").value).toFixed(2);
  $("sOnsets").hidden = !$("sSuggest").checked; $("hz").hidden = !$("sBand").checked;
}
for (const id of ["sWindow", "sSuggest", "sSens", "sMin", "sBand"]) $(id).addEventListener("input", settingsUi);

function busy(on) { $("busy").hidden = $("cancel").hidden = !on; $("reanalyze").disabled = on || !src?.audioSha; }
function stopJob() { if (job) { api("api/cancel", { id: job.id }).catch(() => {}); job = null; } busy(false); }
$("cancel").onclick = () => { const opening = !model.doc; stopJob(); if (opening) close(); else say("Análisis cancelado."); };
$("reanalyze").onclick = () => analyze("again");

async function analyze(purpose) {
  const s = settings(), bad = settingsProblem(s);
  if (bad) return say(bad, "error");
  const mine = { id: null }; stopJob(); job = mine; busy(true); say("Analizando el audio…");
  try {
    mine.id = (await api("api/analyze", { token: src.token, settings: s })).id;
    if (job !== mine) return void api("api/cancel", { id: mine.id }).catch(() => {});
    for (;;) {
      const st = await api(`api/job?id=${mine.id}`);
      if (job !== mine) return;
      if (st.status === "done") break;
      if (st.status !== "running") throw new Error(st.error || "Análisis cancelado.");
      say(`Analizando el audio… ${(st.frames / 1e6).toFixed(1).replace(".", ",")} millones de muestras`);
      await new Promise((r) => setTimeout(r, 120));
    }
    const [a, wave] = await Promise.all([api(`api/result?id=${mine.id}`), fetch(`api/wave?id=${mine.id}`).then((r) => { if (!r.ok) throw new Error("No se pudo leer la onda."); return r.arrayBuffer(); })]);
    if (job !== mine) return;
    api("api/discard", { id: mine.id }).catch(() => {});
    job = null; adopt(purpose, a, wave);
  } catch (e) {
    if (job !== mine) return;
    job = null; say(e.message, "error");
  }
  busy(false); render();
}

function adopt(purpose, a, wave) {
  const first = !model.doc;
  ed.wave = new Waveform(wave);
  if (src.audioSha !== a.sha256) { src.audioSha = a.sha256; setAudio(); }
  const about = `${(a.durationMs / 1000).toFixed(1).replace(".", ",")} s, ${a.onsets.length} sugerencias`;
  if (purpose === "again" && !first) {
    const r = model.reanalyze(a);
    say(`Reanalizado: ${about}. ${r.kept === 1 ? "Se conserva 1 evento" : `Se conservan ${r.kept} eventos`}.` + (r.beyond ? ` ${r.beyond} ${r.beyond === 1 ? "queda" : "quedan"} después del final: muévalos o elimínelos antes de guardar.` : ""), r.beyond ? "warn" : "");
  } else { model.attach(a, { sound: src.sound, resource: src.resource }); say(`Audio analizado: ${about}.`); }
  if (first) { ed.view = View.fit(model.duration, tl.w); } else ed.view.clamp(model.duration, tl.w);
}

// ================================================================ guardar

async function save(extra = {}) {
  if (!model.doc || saving) return false;
  // Aplica lo que se esté escribiendo en un campo.
  if (document.activeElement?.matches("input")) document.activeElement.blur();
  if (document.querySelector("#events .bad")) { say("Corrija el campo marcado antes de guardar.", "error"); return false; }
  const doc = model.doc, events = doc.events, sent = src;
  saving = true; $("save").disabled = true;
  try {
    const r = await api("api/save", { token: src.token, doc, rev: src.rev, audioSha: src.audioSha, ...extra });
    if (r.problems) {
      serverProblems = r.problems; const i = eventIndex(r.problems[0]);
      if (i !== null) { model.selection = { kind: "event", i }; reveal(); }
      render(); say(`No se ha guardado: ${explain(r.problems[0], doc)}`, "error"); return false;
    }
    if (r.needsPath) {
      const { path } = await api("/api/pick", { kind: "save", name: `${src.resource.split(/[:/]/).at(-1)}.json` });
      saving = false; return path ? save({ saveTo: path }) : false;
    }
    if (r.conflict) {
      saving = false;
      const why = [r.conflict.includes("map") && "El archivo .json ha cambiado en el disco desde que lo abrió. Si continúa, esos cambios se perderán.",
        r.conflict.includes("audio") && "El audio ha cambiado desde que lo abrió. El mapa quedará desactualizado hasta que lo reanalice."];
      const c = await ask("¿Guardar de todos modos?", why, [{ value: "", label: "Cancelar", kind: "ghost" }, { value: "yes", label: "Guardar", kind: "primary" }]);
      return c ? save({ force: true }) : false;
    }
    if (extra.copyTo) { say(`Copia guardada en ${r.where}`); return true; }
    if (src === sent) {
      src.rev = r.rev; src.where = r.where;
      if (model.doc?.events === events) model.dirty = false;
      say(`Guardado en ${r.where}`); render();
    }
    return true;
  } catch (e) { say(e.message, "error"); toast("No se ha guardado"); return false; } finally { saving = false; $("save").disabled = false; }
}
$("save").onclick = () => save();
async function saveCopy() {
  if (!model.doc) return;
  const { path } = await api("/api/pick", { kind: "save", name: `${src.resource.split(/[:/]/).at(-1)}.json` }).catch((e) => (toast(e.message), {}));
  if (path) save({ copyTo: path });
}
$("copy").onclick = saveCopy;

// ================================================================ dibujo de los paneles

function render() {
  const d = model.doc, s = model.selection;
  $("dirty").hidden = !model.dirty; tell({ type: "dirty", value: model.dirty });
  $("undo").disabled = !model.past.length; $("redo").disabled = !model.future.length;
  $("play").disabled = !model.audio; for (const id of ["save", "copy", "add"]) $(id).disabled = !d;
  $("label").value = model.label; $("strength").value = model.strength;
  clock(); tl.draw();

  const problems = serverProblems.length ? serverProblems : model.problems();
  $("problemBox").hidden = !problems.length;
  $("problems").innerHTML = problems.slice(0, 50).map((p) => `<div>${esc(explain(p, d))}${eventIndex(p) !== null ? `<button class="btn sm" data-i="${eventIndex(p)}">Ver</button>` : ""}</div>`).join("");

  $("banner").hidden = !(model.differs || (d && src && !src.audioSha));
  if (model.differs) { $("bannerText").textContent = "Este mapa se hizo para otra versión del audio: los eventos pueden no coincidir."; $("bannerBtn").textContent = "Reanalizar y conservar eventos"; }
  else { $("bannerText").textContent = "Este mapa se ha abierto sin su audio."; $("bannerBtn").textContent = "Abrir audio…"; }

  const n = d?.events.length ?? 0;
  $("evTitle").textContent = `Eventos (${n})`; $("noEvents").hidden = n > 0; $("events").hidden = !n;
  $("events").style.height = `${Math.min(300, n * 32)}px`;
  if (s?.kind === "event") {
    const box = $("events"), y = s.i * 32;
    if (y < box.scrollTop || y + 32 > box.scrollTop + box.clientHeight) box.scrollTop = y - 64;
  }
  renderEvents();
  const labels = [...new Set((d?.events ?? []).map((e) => e.type))].slice(0, 50).join(" ");
  if ($("labels").dataset.v !== labels) { $("labels").dataset.v = labels; $("labels").innerHTML = labels.split(" ").filter(Boolean).map((l) => `<option value="${esc(l)}">`).join(""); }

  const sg = model.suggestions;
  $("sgTitle").textContent = `Sugerencias (${sg.length})`; $("minAcceptV").value = (+$("minAccept").value).toFixed(2);
  $("acceptAll").textContent = `Aceptar todas como «${model.label}»`; $("acceptAll").disabled = !sg.length;
  if ($("sug").list !== sg) {
    $("sug").list = sg;
    $("sug").innerHTML = sg.slice(0, 500).map((o, i) => `<div data-i="${i}"><button class="at mono">${Math.round(o.timeMs)} ms</button><span class="muted">fuerza ${o.strength.toFixed(2)} · ±${o.uncertaintyMs.toFixed(0)} ms</span><button class="btn sm" data-ok>Aceptar</button></div>`).join("") + (sg.length > 500 ? `<p class="small muted">Y ${sg.length - 500} más: acerque la línea de tiempo para verlas.</p>` : "");
  }
  $("sug").querySelector(".on")?.classList.remove("on");
  if (s?.kind === "suggestion") { const row = $("sug").querySelector(`[data-i="${s.i}"]`); row?.classList.add("on"); row?.scrollIntoView({ block: "nearest" }); }

  const a = model.audio;
  $("srcInfo").innerHTML = [a && `${a.sampleRate} Hz, ${a.channels} ${a.channels === 1 ? "canal" : "canales"}, ${a.durationMs} ms`, a?.clippedFrames && `${a.clippedFrames} muestras saturadas`, src?.where ? `Se guarda en ${src.where}` : "Aún sin ubicación", a && `SHA-256 ${a.sha256.slice(0, 16)}…`].filter(Boolean).map(esc).join("<br>");
  for (const f of ["resource", "sound"]) { const el = $(f); if (document.activeElement !== el) el.value = d?.[f] ?? ""; el.classList.toggle("bad", problems.some((p) => p.path === `/source/${f}`)); }
  $("resource").readOnly = src?.kind === "pack";
}

/** Solo existen en la página las filas a la vista. */
function renderEvents() {
  const box = $("events"), ev = model.doc?.events ?? [], from = Math.max(0, Math.floor(box.scrollTop / 32) - 2), to = Math.min(ev.length, from + 15);
  const active = document.activeElement?.closest?.(".ev") ? { i: +document.activeElement.closest(".ev").dataset.i, f: document.activeElement.dataset.f, v: document.activeElement.value } : null;
  if (active?.f && box.list === ev && active.i >= from && active.i < to && box.from === from) { mark(); return; }
  box.list = ev; box.from = from;
  let html = `<div style="height:${ev.length * 32}px"></div>`;
  for (let i = from; i < to; i++) html += `<div class="ev" data-i="${i}" style="top:${i * 32}px"><button class="num" aria-label="Seleccionar evento ${i + 1}">${i + 1}</button>
    <input class="input mono" data-f="timeMs" value="${ev[i].timeMs}" inputmode="numeric" aria-label="Tiempo en milisegundos"><input class="input mono" data-f="type" value="${esc(ev[i].type)}" spellcheck="false" aria-label="Etiqueta">
    <input class="input mono" data-f="strength" value="${ev[i].strength}" inputmode="decimal" aria-label="Fuerza"><button class="btn sm icon ghost" data-del aria-label="Eliminar evento ${i + 1}">×</button></div>`;
  box.innerHTML = html; mark();
  function mark() { const s = model.selection; box.querySelectorAll(".ev").forEach((r) => r.classList.toggle("on", s?.kind === "event" && +r.dataset.i === s.i)); }
}
$("events").addEventListener("scroll", () => { if (!$("events").contains(document.activeElement) || $("events").from !== Math.max(0, Math.floor($("events").scrollTop / 32) - 2)) renderEvents(); });
$("events").addEventListener("click", (e) => {
  const row = e.target.closest(".ev"); if (!row) return;
  const i = +row.dataset.i;
  if (e.target.closest("[data-del]")) ed.act(() => model.remove(i));
  else if (e.target.closest(".num")) { model.selection = { kind: "event", i }; reveal(); render(); }
});
$("events").addEventListener("change", (e) => {
  const f = e.target.dataset.f, i = +e.target.closest(".ev").dataset.i, text = e.target.value.trim().replace(",", ".");
  const value = f === "type" ? text : Number(text);
  if (f !== "type" && (text === "" || !isFinite(value))) { e.target.classList.add("bad"); return say("Escriba un número.", "error"); }
  try { model.selection = { kind: "event", i }; model.edit(i, { [f]: value }); } catch (x) { e.target.classList.add("bad"); return say(x.message, "error"); }
  // Al confirmar con Tab o con un clic, el foco pasa antes de redibujar.
  setTimeout(() => {
    const at = document.activeElement, row = at?.closest?.(".ev"), field = at?.dataset?.f, same = row && +row.dataset.i === i;
    const go = row && field ? [same ? model.selection.i : +row.dataset.i, field] : null;
    $("events").list = null; $("events").from = -1; if (go) at.blur();
    reveal(); ed.changed();
    if (go) { const next = $("events").querySelector(`.ev[data-i="${go[0]}"] [data-f="${go[1]}"]`); next?.focus(); next?.select(); }
  });
});
$("events").addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur(); });
$("problems").onclick = (e) => { const i = e.target.dataset.i; if (i) { model.selection = { kind: "event", i: +i }; reveal(); render(); } };
$("sug").onclick = (e) => {
  const row = e.target.closest("[data-i]"); if (!row) return;
  if (e.target.closest("[data-ok]")) ed.act(() => model.accept(+row.dataset.i)); else { model.selection = { kind: "suggestion", i: +row.dataset.i }; reveal(); render(); }
};
$("minAccept").oninput = () => { $("minAcceptV").value = (+$("minAccept").value).toFixed(2); };
$("acceptAll").onclick = () => { const n = ed.act(() => model.acceptAll(+$("minAccept").value)); if (n !== undefined) say(n ? `${n} ${n === 1 ? "evento añadido" : "eventos añadidos"} como «${model.label}».` : "No hay sugerencias nuevas por encima de esa fuerza."); };
$("bannerBtn").onclick = () => model.differs ? analyze("again") : openLoose("audio");
for (const f of ["resource", "sound"]) $(f).oninput = () => { model.setId(f, $(f).value.trim()); ed.changed(); };
$("label").oninput = () => { const v = $("label").value.trim(), ok = LABEL.test(v); $("label").classList.toggle("bad", !ok); if (ok) { model.label = v; $("acceptAll").textContent = `Aceptar todas como «${v}»`; } };
$("label").onchange = () => { if ($("label").classList.contains("bad")) { say(LABEL_HELP, "error"); $("label").classList.remove("bad"); $("label").value = model.label; } };
$("strength").onchange = () => { const v = +$("strength").value; if (v >= 0 && v <= 1) model.strength = v; $("strength").value = model.strength; };
$("add").onclick = () => ed.act(() => model.add(model.playhead));

function showMenu(x, y, items) {
  document.querySelector(".menu")?.remove();
  const m = document.createElement("div"); m.className = "menu";
  for (const [text, fn] of items) { const b = document.createElement("button"); b.textContent = text; b.onclick = () => { m.remove(); fn(); }; m.append(b); }
  document.body.append(m);
  m.style.left = `${Math.min(x, innerWidth - m.offsetWidth - 6)}px`; m.style.top = `${Math.min(y, innerHeight - m.offsetHeight - 6)}px`;
  m.firstChild.focus();
}
addEventListener("pointerdown", (e) => { if (!e.target.closest(".menu")) document.querySelector(".menu")?.remove(); }, true);

// ================================================================ reproducción

function togglePlay() {
  if (!model.audio) return;
  if (!audio.paused) return audio.pause();
  if (model.playhead >= model.duration - 1) model.playhead = 0;
  audio.currentTime = model.playhead / 1000;
  audio.play().catch(() => say("Este equipo no puede reproducir el audio. La edición sigue disponible.", "warn"));
}
audio.onplay = () => { $("play").textContent = "Pausar"; requestAnimationFrame(tick); };
audio.onpause = () => { $("play").textContent = "Reproducir"; };
audio.onended = () => setPlayhead(model.duration);
function tick() {
  if (audio.paused) return;
  if (tl.drag?.kind !== "scrub" || !tl.drag.moved) { setPlayhead(audio.currentTime * 1000); if ($("follow").checked && !tl.drag) ed.view.follow(model.playhead, model.duration, tl.w); }
  requestAnimationFrame(tick);
}
$("play").onclick = togglePlay;
$("volume").oninput = () => { audio.volume = +$("volume").value; };
const zoom = (f) => { ed.view.zoom(tl.w / 2, f, model.duration, tl.w); tl.draw(); };
$("zoomIn").onclick = () => zoom(1.5); $("zoomOut").onclick = () => zoom(1 / 1.5);
$("fit").onclick = () => { ed.view = View.fit(model.duration, tl.w); tl.draw(); };
$("undo").onclick = () => { model.undo(); ed.changed(); }; $("redo").onclick = () => { model.redo(); ed.changed(); };
$("help").onclick = () => $("keys").showModal();

addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]")) return;
  const key = e.key.toLowerCase(), cmd = e.ctrlKey || e.metaKey;
  if (e.key === "Escape") return document.querySelector(".menu")?.remove();
  if (cmd && key === "o") { e.preventDefault(); return openLoose(e.shiftKey ? "map" : "audio"); }
  if (!src) return;
  if (cmd && key === "s") { e.preventDefault(); return e.shiftKey ? saveCopy() : save(); }
  const typing = e.target.matches("input:not([type=range]):not([type=checkbox]), select");
  if (!model.doc || typing) return;
  if (cmd && (key === "y" || (key === "z" && e.shiftKey))) { e.preventDefault(); return $("redo").onclick(); }
  if (cmd && key === "z") { e.preventDefault(); return $("undo").onclick(); }
  if (cmd || e.altKey) return;
  const s = model.selection, arrow = { arrowleft: -1, arrowright: 1 }[key];
  if (e.target.matches("input[type=range]") && (arrow || key === "home")) return;
  if (key === " ") { if (e.target.matches("button, summary, input")) e.target.blur(); togglePlay(); }
  else if (key === "delete" || key === "backspace") { if (s?.kind === "event") ed.act(() => model.remove(s.i)); }
  else if (key === "home") ed.seek(0);
  else if (key === "e") ed.act(() => model.add(model.playhead));
  else if (key === "a") { if (s?.kind === "suggestion") ed.act(() => model.accept(s.i)); }
  else if (key === "+" || key === "=") zoom(1.5);
  else if (key === "-") zoom(1 / 1.5);
  else if (arrow) {
    const step = arrow * (e.shiftKey ? 10 : 1);
    if (s?.kind === "event") ed.act(() => model.edit(s.i, { timeMs: model.doc.events[s.i].timeMs + step })); else ed.seek(model.playhead + step * 10);
  } else return;
  e.preventDefault();
});

// ================================================================ mensajes del marco

addEventListener("message", (e) => {
  if (e.origin !== location.origin || e.source !== parent) return;
  const m = e.data;
  if (m.type === "deactivate") audio.pause();
  else if (m.type === "open") openSource(m.payload);
  else if (m.type === "changed") loadList();
  else if (m.type === "target" && m.path !== target?.path) { if (src) pendingTarget = m.path; else loadList(m.path, null); }
});
renderRows();
if (!target) $("rows").innerHTML = '<div class="empty">Aquí verá cada sonido y el estado de su mapa.</div>';
tell({ type: "ready" });
