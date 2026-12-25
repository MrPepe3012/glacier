// El marco: navegación, inicio y mensajería entre herramientas. Cada una vive en su propio iframe y nunca se descarga.
import { $, KIND, api, esc, toast } from "/common.js";

const client = crypto.randomUUID();
const HOME = '<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/>';
const frames = new Map(); // id -> { el, ready, queue, dirty }
let tools = [], current = "home", target = null;

const icon = (paths) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${paths}</svg>`;

function renderNav() {
  const items = [{ id: "home", name: "Inicio", icon: HOME }, ...tools.filter((t) => !t.error)];
  $("nav").innerHTML = items.map((t) => `<button class="nav" data-id="${t.id}" title="${esc(t.name)}" ${t.id === current ? 'aria-current="page"' : ""}>
    ${icon(t.icon)}<span>${esc(t.name)}</span>${frames.get(t.id)?.dirty ? '<span class="dot" role="img" aria-label="Cambios sin guardar" title="Cambios sin guardar"></span>' : ""}</button>`).join("");
}

function send(id, msg) {
  const f = frames.get(id);
  if (!f) return;
  if (f.ready) f.el.contentWindow.postMessage(msg, location.origin);
  else f.queue.push(msg);
}

function show(id) {
  if (id !== "home" && !frames.has(id)) {
    const el = document.createElement("iframe");
    el.title = tools.find((t) => t.id === id).name;
    el.allow = "autoplay; clipboard-read; clipboard-write";
    el.src = `/t/${id}/`;
    $("main").append(el);
    frames.set(id, { el, ready: false, queue: target ? [{ type: "target", path: target }] : [], dirty: false });
  }
  if (id !== current && current !== "home") send(current, { type: "deactivate" });
  current = id;
  $("home").hidden = id !== "home";
  for (const [k, f] of frames) f.el.style.visibility = k === id ? "visible" : "hidden";
  if (id === "home") loadRecents(); else frames.get(id).el.focus();
  renderNav();
}

async function setTarget(path, from) {
  if (path === target) return;
  target = path;
  for (const id of frames.keys()) if (id !== from) send(id, { type: "target", path });
  await api("/api/remember", { path }).catch((e) => toast(e.message));
}

addEventListener("message", (e) => {
  const from = [...frames].find(([, f]) => f.el.contentWindow === e.source)?.[0];
  if (!from || e.origin !== location.origin) return;
  const m = e.data, f = frames.get(from);
  if (m.type === "ready") { f.ready = true; f.queue.splice(0).forEach((q) => send(from, q)); }
  else if (m.type === "dirty") { f.dirty = m.value; renderNav(); }
  else if (m.type === "target") setTarget(m.path, from);
  else if (m.type === "changed") { for (const id of frames.keys()) if (id !== from) send(id, { type: "changed" }); }
  else if (m.type === "open" && tools.some((t) => t.id === m.tool && !t.error)) { show(m.tool); send(m.tool, { type: "open", payload: m.payload }); }
});

async function loadRecents() {
  try {
    const { recents } = await api("/api/state?detected=0");
    const on = tools.filter((t) => !t.error);
    $("recents").innerHTML = recents.map((r) => `<div class="rec" data-path="${esc(r.path)}">
      <div class="n"><div>${esc(r.name)}</div><div class="muted small" title="${esc(r.path)}">${KIND[r.kind]} · ${esc(r.path)}</div></div>
      ${on.map((t) => `<button class="btn sm" data-tool="${t.id}">${esc(t.name)}</button>`).join("")}
      <button class="btn sm ghost" data-forget title="Solo lo quita de esta lista">Quitar</button></div>`).join("")
      || '<p class="muted">Aquí aparecerán los packs y mods que vaya usando.</p>';
  } catch (e) { $("recents").innerHTML = `<div class="note err">${esc(e.message)}</div>`; }
}
$("recents").addEventListener("click", async (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const path = b.closest(".rec").dataset.path;
  if (b.dataset.tool) { show(b.dataset.tool); setTarget(path); }
  else { await api("/api/forget", { path }); loadRecents(); }
});
$("nav").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) show(b.dataset.id); });
$("cards").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) show(b.dataset.id); });

async function loadStatus() {
  const { missing } = await api("/api/status");
  $("status").innerHTML = missing.map((m) => `<b>Falta ${esc(m.name)}</b>Necesario para ${esc(m.affects)}.<br><code>${esc(m.fix)}</code>`).join("<br><br>") || "Todo listo";
}

const beat = () => fetch(`/api/heartbeat?client=${client}`).catch(() => {});
setInterval(beat, 20000); beat();
addEventListener("pageshow", beat);
addEventListener("pagehide", () => navigator.sendBeacon(`/api/bye?client=${client}`, ""));
addEventListener("beforeunload", (e) => { if ([...frames.values()].some((f) => f.dirty)) e.preventDefault(); });

try {
  tools = (await api("/api/tools")).tools;
  $("cards").innerHTML = tools.map((t) => `<button class="card" data-id="${t.id}" ${t.error ? "disabled" : ""}>${icon(t.icon)}
    <strong>${esc(t.name)}</strong><span class="${t.error ? "bad" : ""}">${esc(t.error ? "No se ha podido cargar: " + t.error : t.description)}</span></button>`).join("");
  target = (await api("/api/state?detected=0")).last;
  show("home");
  loadStatus();
} catch (e) { $("cards").innerHTML = `<div class="note err">${esc(e.message)}</div>`; }
