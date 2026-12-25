// Utilidades compartidas por el marco y las herramientas.
export const $ = (id) => document.getElementById(id);
export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export async function api(path, body, raw) {
  const opts = body === undefined ? {} : {
    method: "POST", body: raw ? body : JSON.stringify(body),
    headers: { "Content-Type": raw ? "application/octet-stream" : "application/json", "X-Blizzard": "1" },
  };
  let res;
  try { res = await fetch(path, opts); } catch { throw new Error("Blizzard Studio no responde. Vuelva a abrir la aplicación; esta ventana conserva su trabajo."); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Error ${res.status}`);
  return data;
}

let toastTimer;
export function toast(text) {
  let t = $("toast");
  if (!t) { t = document.createElement("div"); t.id = "toast"; t.className = "toast"; t.setAttribute("role", "status"); document.body.append(t); }
  t.textContent = text; t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
}

/** Diálogo con botones [{value, label, kind}]; devuelve el valor pulsado o null. */
export function ask(title, paragraphs, buttons) {
  return new Promise((resolve) => {
    const d = document.createElement("dialog");
    d.innerHTML = `<h3>${esc(title)}</h3>${[].concat(paragraphs).filter(Boolean).map((p) => `<p>${esc(p)}</p>`).join("")}
      <div class="foot">${buttons.map((b) => `<button class="btn ${b.kind || ""}" value="${b.value}">${esc(b.label)}</button>`).join("")}</div>`;
    d.querySelectorAll("button").forEach((b) => { b.onclick = () => d.close(b.value); });
    d.onclose = () => { d.remove(); resolve(d.returnValue || null); };
    document.body.append(d); d.showModal();
  });
}

export const KIND = { pack: "Resource pack", resources: "Recursos", zip: "Pack .zip", mod: "Mod" };
