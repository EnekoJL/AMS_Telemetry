// AMS Telemetry Viewer: wiring (session load, laps, buttons, keyboard, drag & drop).
import { Animation } from "./anim.js";
import { api } from "./api.js";
import { Charts } from "./charts.js";
import { escapeHtml, fmtBytes, fmtDuration, setLimits } from "./format.js";
import { CursorBar } from "./hud.js";
import { Latest } from "./latest.js";
import { LapTower, renderSummary } from "./laps.js";
import { layout, panelDef, resetLayout, saveLayout } from "./layout.js";
import { TrackMap } from "./map.js";
import { Sessions } from "./sessions.js";
import { SetupForm, setupSummary } from "./setup.js";
import { LapView } from "./lap_view.js";
import { on, setView, state, tvZoom } from "./state.js";
import { toggleTheme } from "./theme.js";

const $ = (id) => document.getElementById(id);

const charts = new Charts($("panels"), { toast });
const cursorBar = new CursorBar($("cursorbar"));
const map = new TrackMap($("map"), { onPick: (t) => charts.showCursor(t) });
const tower = new LapTower($("tower"), { onSelect: selectLap, onPickGate: pickGate, onAutoGate: autoGate, onCompare: () => toggleLaps(true) });
const setupForm = new SetupForm({ toast, onSaved: (id, setup) => setupSaved(id, setup) });
const sessions = new Sessions({ onOpen: (id) => openSession(id), onEdit: (id, opts) => setupForm.open(id, opts), toast });
const anim = new Animation($("anim"), { onTime: (t) => charts.showCursor(t), onClose: () => toggleAnim(false), visible: () => !lapView.open, toast });
const lapView = new LapView($("lap-view"), { toast });

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

// ---- session ----------------------------------------------------------------------

const opening = new Latest();

async function openSession(id) {
  const isCurrent = opening.next();
  let meta, track, laps;
  try {
    [meta, track, laps] = await Promise.all([api.meta(id), api.track(id), api.laps(id)]);
  } catch (err) {
    if (isCurrent()) toast(`No se pudo abrir ${id}: ${err.message}`, true);
    return;
  }
  if (!isCurrent()) return;                                // another one was opened meanwhile
  state.sessionId = id;
  state.meta = meta;
  state.catalog = new Map(meta.channels.map((c) => [c.id, c]));
  state.duration = meta.duration_s;
  state.trackT0Fix = track.t.length ? track.t[0] : null;
  state.view = { t0: -1, t1: -1 };
  state.cursorT = null;
  state.laps = laps;
  state.selectedLap = null;
  setLimits(meta.limits);
  history.replaceState(null, "", `#s=${encodeURIComponent(id)}`);

  $("welcome").hidden = true;
  renderHeader(meta);
  renderBanners(meta.meta);
  applyVisibility();
  try {
    map.rot = layout.mapRotation || 0;
    $("map-rot0").textContent = `${map.rot}°`;
    map.setTrack(track);
    map.setGate(laps.gate);
  } catch (err) { console.warn("map", err); }
  tower.render();
  renderSummary($("summary"), { onClearLap: () => selectLap(null) });
  cursorBar.build();
  setView(0, meta.duration_s);
  charts.build();
  requestAnimationFrame(() => map.invalidate());
  requestCursorValues(Math.min(1, meta.duration_s));
  lapView.reset();
  anim.reset();
  if (anim.open) anim.show();
}

function renderHeader(meta) {
  const m = meta.meta;
  const d = new Date(m.start_utc);
  const title = `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${m.start_utc.slice(11, 16)} UTC`;
  const src = { gps: "", filename: " (fecha del nombre del fichero)", upload: " (fecha de subida)" }[m.date_source] || "";
  const st = m.setup || {};
  const summary = setupSummary(st);
  $("session-info").innerHTML =
    (st.name ? `<span class="title-stack"><span class="title">${escapeHtml(st.name)}</span><span class="meta-date">${escapeHtml(title)}</span></span>`
      : `<span class="title">${escapeHtml(title)}</span>`) +
    `<button id="btn-setup" class="setup-chip${summary ? "" : " empty"}" title="Nombre y configuración de la moto en esta sesión (editar)">` +
    `${summary ? escapeHtml(summary) : "＋ Configuración de la moto"} ✎</button>` +
    (m.sim_data ? `<span class="sim-pill">SIM</span>` : "") +
    `<span class="meta">${fmtDuration(meta.duration_s)} de grabación${escapeHtml(src)}, ${escapeHtml(m.source_name)}, ${m.recorder ? `grabada con ${escapeHtml(m.recorder)}` : `firmware ${escapeHtml(m.fw_version || "?")}${m.debug_build ? " (Debug)" : ""}`}</span>`;
  $("btn-setup").addEventListener("click", () => setupForm.open(state.sessionId));
}

/** Setup saved from the form: refresh every place that shows it. */
function setupSaved(id, setup) {
  if (id === state.sessionId) {
    state.meta.meta.setup = Object.keys(setup).length ? setup : null;
    renderHeader(state.meta);
  }
  if (sessions.isOpen) sessions.refresh();
}

function renderBanners(m) {
  const out = [];
  if (m.sim_data) out.push(`<div class="banner banner-sim">Datos simulados: esta grabación se hizo con FEATURE_SIM_DATA_ENABLE, nada se midió en la moto.</div>`);
  if (m.lost_records) out.push(`<div class="banner banner-warn">Se perdieron ${m.lost_records} registros en la placa (${m.seq_gaps} huecos). Las líneas se cortan donde faltan datos.</div>`);
  if (m.truncated || m.decode_errors) out.push(`<div class="banner banner-warn">El fichero tiene ${m.truncated} registros cortados y ${m.decode_errors} que no se pudieron leer.</div>`);
  $("banners").innerHTML = out.join("");
}

// ---- laps --------------------------------------------------------------------------

function selectLap(lap) {
  state.selectedLap = lap;
  tower.render();
  renderSummary($("summary"), { onClearLap: () => selectLap(null) });
  map.setLap(lap);
  history.replaceState(null, "", `#s=${encodeURIComponent(state.sessionId)}${lap && lap.kind === "lap" ? `&lap=${lap.n}` : ""}`);
  if (lap) {
    const pad = (lap.t1 - lap.t0) * 0.02;
    setView(lap.t0 - pad, lap.t1 + pad);
  } else {
    setView(0, state.duration);
  }
  charts.redraw();
  if (anim.open) anim.setLap();
}

function applyLaps(report, message) {
  state.laps = report;
  state.selectedLap = null;
  map.setGate(report.gate);
  map.setLap(null);
  tower.render();
  renderSummary($("summary"), { onClearLap: () => selectLap(null) });
  charts.redraw();
  lapView.reset();                                         // its laps were timed at the old line
  if (anim.open) anim.setLap();
  if (message) toast(message);
}

function pickGate() {
  toggleAnim(false);
  if (!layout.mapVisible) toggleMap();
  map.startPick(async (lat, lon) => {
    const id = state.sessionId;
    try {
      const report = await api.setGate(id, lat, lon);
      if (state.sessionId !== id) return;
      const n = report.summary.laps;
      applyLaps(report, n ? `Meta movida: ${n} ${n === 1 ? "vuelta" : "vueltas"}` : "Meta movida: ninguna vuelta completa con esta meta");
    } catch (err) { toast(err.message, true); }
  });
}

async function autoGate() {
  const id = state.sessionId;
  try {
    const report = await api.resetGate(id);
    if (state.sessionId === id) applyLaps(report, "Meta automática");
  } catch (err) { toast(err.message, true); }
}

// ---- cursor -> strip, chips, map ------------------------------------------------------

let atInflight = false;
let atPending = null;

async function requestCursorValues(t) {
  if (!state.sessionId) return;
  if (atInflight) { atPending = t; return; }
  atInflight = true;
  try {
    const res = await api.at(state.sessionId, t);
    cursorBar.update(t, res.values);
    charts.setValues(res.values);
  } catch { /* the next move retries */ }
  atInflight = false;
  if (atPending !== null) {
    const next = atPending;
    atPending = null;
    requestCursorValues(next);
  }
}

let rafPending = false;
on("cursor", () => {
  if (rafPending) return;
  rafPending = true;
  requestAnimationFrame(() => {
    rafPending = false;
    map.setCursor(state.cursorT);
    requestCursorValues(state.cursorT);
  });
});

// ---- visibility -------------------------------------------------------------------------

function applyVisibility() {
  const has = !!state.sessionId;
  const comparing = lapView.open;     // replaces the time charts
  $("btn-laps").setAttribute("aria-pressed", lapView.open);
  $("panels").hidden = comparing;
  if (comparing) {
    ["deck", "cursorbar", "btn-add-chart"].forEach((id) => { $(id).hidden = true; });
    return;
  }
  $("deck").hidden = !has;
  $("deck").classList.toggle("collapsed", !layout.deckVisible);
  $("deck").classList.toggle("no-map", !layout.mapVisible && !anim.open);
  $("map-wrap").hidden = anim.open;
  $("btn-anim").setAttribute("aria-pressed", anim.open);
  $("cursorbar").hidden = !has;
  $("btn-add-chart").hidden = !has;
  $("cursorbar").classList.toggle("hidden", !layout.hudVisible);
  $("btn-deck").setAttribute("aria-pressed", layout.deckVisible);
  $("btn-map").setAttribute("aria-pressed", layout.mapVisible);
  $("btn-hud").setAttribute("aria-pressed", layout.hudVisible);
  setTimeout(() => { map.invalidate(); charts.onResize(); }, 80);
}

/** Comparar vueltas view: replaces the time charts until closed (button, V or Esc). */
function toggleLaps(force) {
  if (!state.sessionId) return;
  const open = force ?? !lapView.open;
  if (open) anim.pause();
  if (open) lapView.show(); else lapView.hide();
  applyVisibility();
  if (!open) requestAnimationFrame(() => charts.build());
}

/** The 3D bike takes the place of the map (button, A or Esc). */
function toggleAnim(force) {
  if (!state.sessionId) return;
  const open = force ?? !anim.open;
  if (open === anim.open) return;
  if (open) {
    if (lapView.open) toggleLaps(false);
    layout.deckVisible = true;
    anim.show();
  } else {
    anim.toggleFull(false);
    anim.hide();
  }
  applyVisibility();
}

function toggle(key) { layout[key] = !layout[key]; saveLayout(); applyVisibility(); }
function toggleMap() {
  if (anim.open) { layout.mapVisible = true; saveLayout(); toggleAnim(false); return; }
  if (!layout.deckVisible) layout.deckVisible = true;
  toggle("mapVisible");
}

// ---- popovers --------------------------------------------------------------------------

function showPopover(pop, anchor, html) {
  const visible = !pop.hidden;
  closePopovers();
  if (visible) return;
  pop.innerHTML = html;
  const r = anchor.getBoundingClientRect();
  pop.style.top = `${r.bottom / tvZoom + 6}px`;
  pop.style.right = `${Math.max(8, (window.innerWidth - r.right) / tvZoom)}px`;
  pop.hidden = false;
}

function closePopovers() {
  $("panels-menu").hidden = true;
  $("files-menu").hidden = true;
  $("picker").hidden = true;
}

function panelsMenu() {
  const shown = new Set(charts.panels.map((p) => p.def.id));
  return layout.order.map((id) => panelDef(id))
    .filter((p) => p && shown.has(p.id))
    .map((p) => `<label class="row"><input type="checkbox" data-panel="${p.id}" ${layout.hidden[p.id] ? "" : "checked"}> ${escapeHtml(p.title)}</label>`)
    .join("") + `<div class="row"><button id="menu-add-chart" class="small">＋ Añadir gráfica</button>
      <button id="layout-reset" class="small ghost">Restablecer todo</button></div>`;
}

$("btn-panels").addEventListener("click", (e) => {
  if (state.sessionId) showPopover($("panels-menu"), e.currentTarget, panelsMenu());
});
$("panels-menu").addEventListener("change", (e) => {
  const id = e.target.dataset.panel;
  if (id) charts.setHidden(id, !e.target.checked);
});
$("panels-menu").addEventListener("click", (e) => {
  if (e.target.id === "menu-add-chart") {
    closePopovers();
    charts.addCustom();
  }
  if (e.target.id === "layout-reset") {
    resetLayout();
    closePopovers();
    applyVisibility();
    charts.build();
  }
});

$("btn-files").addEventListener("click", async (e) => {
  if (!state.sessionId) return;
  const anchor = e.currentTarget;
  const id = state.sessionId;
  let files;
  try { ({ files } = await api.files(id)); } catch (err) { toast(err.message, true); return; }
  if (state.sessionId !== id) return;
  showPopover($("files-menu"), anchor,
    `<div class="row"><a href="${api.zipUrl(id)}" download><b>Descargar todo en un zip</b></a></div>` +
    files.map((f) => `<div class="row"><a href="${api.fileUrl(id, f.name)}" download>${escapeHtml(f.name)}</a><span class="size">${fmtBytes(f.size_B)}</span></div>`).join("") +
    `<div class="row dim">Carpeta: AMS_Telemetry/logs/${escapeHtml(id)}</div>`);
});

// ---- buttons -----------------------------------------------------------------------------

$("btn-sessions").addEventListener("click", () => sessions.open());
$("btn-add-chart").addEventListener("click", () => charts.addCustom());
$("btn-deck").addEventListener("click", () => toggle("deckVisible"));
$("btn-map").addEventListener("click", toggleMap);
$("btn-hud").addEventListener("click", () => toggle("hudVisible"));
$("btn-laps").addEventListener("click", () => toggleLaps());
$("btn-anim").addEventListener("click", (e) => { toggleAnim(); e.currentTarget.blur(); });     // space = play, not this button
$("btn-reset").addEventListener("click", () => (state.selectedLap ? selectLap(null) : charts.resetZoom()));
$("btn-theme").addEventListener("click", toggleTheme);
on("theme", () => {
  if (!state.sessionId) return;
  if (lapView.open) { lapView.render(); return; }     // the time charts are rebuilt when it closes
  charts.build();
  requestCursorValues(state.cursorT ?? Math.min(1, state.duration));
});
$("btn-help").addEventListener("click", () => { $("help").hidden = false; });
// ---- map: zoom, rotation (kept for every session: same circuit), full screen ----

function setRotation(deg) {
  map.setRotation(deg);
  layout.mapRotation = map.rot;
  saveLayout();
  $("map-rot0").textContent = `${map.rot}°`;
}

function toggleMapFull(force) {
  const full = force ?? !$("map-wrap").classList.contains("full");
  $("map-wrap").classList.toggle("full", full);
  $("deck").classList.toggle("map-full", full);
  $("map-full").textContent = full ? "✕" : "⤢";
  $("map-full").title = full ? "Salir de pantalla completa (Esc)" : "Mapa a pantalla completa (Esc para volver)";
  document.body.style.overflow = full ? "hidden" : "";
  requestAnimationFrame(() => { map.applyGeometry(); map.fit(); });
}

$("map-zin").addEventListener("click", () => map.zoomBy(0.5));
$("map-zout").addEventListener("click", () => map.zoomBy(-0.5));
$("map-rotl").addEventListener("click", () => setRotation(map.rot - 15));
$("map-rotr").addEventListener("click", () => setRotation(map.rot + 15));
$("map-rot0").addEventListener("click", () => setRotation(0));
$("map-straight").addEventListener("click", () => {
  const gate = state.laps?.gate;
  if (!gate) { toast("Sin meta: pon una con «Mover meta» o gira con ⟲ ⟳", true); return; }
  // riding direction at the finish line pointing right; pressed again: pointing left
  const right = Math.round(90 - gate.heading_deg);
  const norm = (d) => ((d % 360) + 540) % 360 - 180;
  setRotation(norm(map.rot) === norm(right) ? right + 180 : right);
});
$("map-full").addEventListener("click", () => toggleMapFull());
let mapResizeTimer = null;
window.addEventListener("resize", () => {
  clearTimeout(mapResizeTimer);
  mapResizeTimer = setTimeout(() => map.invalidate(), 120);
});

$("btn-sat").addEventListener("click", (e) => {
  const sat = e.currentTarget.getAttribute("aria-pressed") !== "true";
  e.currentTarget.setAttribute("aria-pressed", sat);
  map.setSatellite(sat);
});
document.querySelectorAll("[data-close]").forEach((b) =>
  b.addEventListener("click", () => { $(b.dataset.close).hidden = true; }));
document.addEventListener("click", (e) => {
  if (!e.target.closest(".popover") && !e.target.closest("#btn-panels") && !e.target.closest("#btn-files")
      && !e.target.closest('[data-act="add"]') && !e.target.closest("#btn-add-chart")) closePopovers();
});

// ---- keyboard ------------------------------------------------------------------------------

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && e.target.closest(".popover")) { closePopovers(); return; }   // from its search box too
  if (e.target.closest("input, select, textarea") || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key;
  if (k === "Escape") {
    if (map.picking) map.stopPick();
    else if ($("map-wrap").classList.contains("full")) toggleMapFull(false);
    else if (anim.open && $("anim").classList.contains("full")) anim.toggleFull(false);
    else if (setupForm.isOpen) setupForm.close();
    else if (!$("help").hidden) $("help").hidden = true;
    else if (!$("drawer").hidden) sessions.close();
    else if (!$("panels-menu").hidden || !$("files-menu").hidden || !$("picker").hidden) closePopovers();
    else if (lapView.open) { if (!lapView.restore()) toggleLaps(false); }
    else if (charts.restore()) return;
    else if (anim.open) toggleAnim(false);
    else if (state.selectedLap) selectLap(null);
    return;
  }
  if (k === "?") { $("help").hidden = !$("help").hidden; return; }
  if (k.toLowerCase() === "t") { cycleTv(); return; }
  if (!state.sessionId) return;
  const key = k.toLowerCase();
  if (key === "v") { toggleLaps(); return; }
  if (lapView.open) { if (key === "f") lapView.maxUnderMouse(); return; }
  if (key === "a") toggleAnim();
  else if (k === " " && anim.open && !e.target.closest("button")) { anim.toggle(); e.preventDefault(); }
  else if (key === "g" && anim.open) anim.toggleCompare();
  else if (key === "m") toggleMap();
  else if (key === "r") toggle("deckVisible");
  else if (key === "h") toggle("hudVisible");
  else if (k === "0") (state.selectedLap ? selectLap(null) : charts.resetZoom());
  else if (k === "ArrowLeft") { charts.pan(-0.25); e.preventDefault(); }
  else if (k === "ArrowRight") { charts.pan(0.25); e.preventDefault(); }
  else if (k === "+" || k === "=") charts.zoomBy(0.5);
  else if (k === "-" || k === "_") charts.zoomBy(2);
  else if (key === "f") {
    const p = charts.panelUnderMouse() || charts.maxPanel;
    if (p) charts.toggleMax(p);
  }
});

/** T: modo tele off -> 150 -> 175 -> 200 % -> off. Reloads the page (the
 *  scale is set before the charts load, js/tv_boot.js); the hash keeps the
 *  session and view. */
function cycleTv() {
  const steps = [1, 1.5, 1.75, 2];
  const next = steps[(steps.indexOf(tvZoom) + 1) % steps.length];
  const url = new URL(location.href);
  if (next === 1) url.searchParams.delete("tv"); else url.searchParams.set("tv", String(Math.round(next * 100)));
  location.replace(url);
}

// ---- drag & drop anywhere -------------------------------------------------------------------

let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  if ([...(e.dataTransfer?.types || [])].includes("Files")) { dragDepth++; $("drop-overlay").hidden = false; }
});
window.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; $("drop-overlay").hidden = true; } });
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => {
  e.preventDefault();
  dragDepth = 0;
  $("drop-overlay").hidden = true;
  const file = e.dataTransfer?.files?.[0];
  if (file) sessions.upload(file);
});

// ---- toast ------------------------------------------------------------------------------------

let toastTimer = null;
function toast(message, error = false) {
  const el = $("toast");
  el.textContent = message;
  el.className = "toast" + (error ? " error" : "");
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, error ? 7000 : 3500);
}

// ---- start ------------------------------------------------------------------------------------

(async function start() {
  api.version().then((v) => { $("version").textContent = `v${v.version}`; }).catch(() => {});
  const params = new URLSearchParams(location.hash.slice(1));
  const fromHash = params.get("s");
  if (fromHash) {
    await openSession(fromHash);
    const lapN = params.get("lap");                // #s=<id>&lap=3 opens on that lap
    const lap = lapN && state.laps?.laps.find((l) => l.kind === "lap" && String(l.n) === lapN);
    if (lap) selectLap(lap);
    if (params.get("v") === "laps") toggleLaps(true); // #s=<id>&v=laps opens Comparar vueltas
    if (params.get("v") === "anim") toggleAnim(true);      // #s=<id>&v=anim opens the animation
    if (params.get("v") === "sessions") sessions.open();   // #s=<id>&v=sessions opens the sessions page
    return;
  }
  try {
    const { sessions: list, loose } = await api.sessions();
    if (list.length) await openSession(list[0].id);
    else if (loose.length) sessions.open();
  } catch (err) {
    toast(`No hay conexión con el visor: ${err.message}`, true);
  }
})();
