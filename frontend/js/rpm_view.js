// "Contra rpm" view: full-throttle pulls (found by the backend, /pulls) with
// their signals against rpm, so pulls of different sessions (L40, L60, L80 ...)
// overlay on the same x axis. Colour = pull (fixed while it is selected),
// line style = signal (continuous = measured, dashed = target). Every pull is
// named by its session (name / bike setup) and its value at the cursor rpm is
// shown in each chart's header and in the table.
import { api } from "./api.js";
import { escapeHtml, fmtTime } from "./format.js";
import { dateLabel, sessionLabel, setupSummary } from "./setup.js";
import { state, tvZoom } from "./state.js";

const css = getComputedStyle(document.documentElement);
const cssVar = (name) => css.getPropertyValue(name).trim();
const C = { ink2: cssVar("--ink-2"), grid: cssVar("--line-soft"), axis: cssVar("--line") };
// Whole pixels: uPlot scales only the integer part of a font size ("11.5px" -> "11.8px" at 150 %).
const FONT = '400 12px "IBM Plex Sans", "Segoe UI", sans-serif';
const HEIGHT = 170;
const SLOTS = 7;
const SYNC = "ams-rpm";
const FOLD_KEY = "ams.rpm.sideFolded";
const LAYOUT_KEY = "ams.rpm.layout";      // {order: [chart id], collapsed: {id: true}}

// One chart per signal the Ls decision uses (doc section 5.2).
// lines: [signal, dashed]; values shown: first line (/ second line).
const CHARTS = [
  { id: "par", title: "Par", unit: "Nm", d: 1, lines: [["inverter.torque_actual_Nm", false], ["inverter.torque_demand_Nm", true]],
    note: "continua = real, discontinua = pedido" },
  { id: "nmA", title: "Nm por amperio", unit: "Nm/A", d: 3, lines: [["nm_per_A", false]],
    note: "par real / Is: más alto = mejor aprovecha la corriente" },
  { id: "id", title: "Id", unit: "A", d: 0, lines: [["inverter.id_A", false], ["inverter.target_id_A", true]],
    note: "continua = real, discontinua = consigna; negativa = debilitando" },
  { id: "iq", title: "Iq", unit: "A", d: 0, lines: [["inverter.iq_A", false], ["inverter.target_iq_A", true]],
    note: "continua = real, discontinua = consigna" },
  { id: "is", title: "Is", unit: "A", d: 0, lines: [["inverter.is_A", false]], note: "√(Id² + Iq²)" },
  { id: "mod", title: "Modulación", unit: "%", d: 1, lines: [["inverter.mod_index_pct", false]],
    note: "plana arriba = sin tensión de sobra" },
  { id: "lq", title: "Lq aparente", unit: "µH", d: 1, lines: [["inverter.lq_app_uH", false]] },
  { id: "vbat", title: "Vbat", unit: "V", d: 1, lines: [["inverter.battery_voltage_V", false]],
    note: "compara pasadas con Vbat parecida" },
];

// Columns of the table at the cursor: [signal, header, unit, decimals].
const COLUMNS = [
  ["inverter.torque_actual_Nm", "Par", "Nm", 1], ["nm_per_A", "Nm/A", "", 3], ["inverter.is_A", "Is", "A", 0],
  ["inverter.id_A", "Id", "A", 0], ["inverter.mod_index_pct", "Modulación", "%", 1],
  ["inverter.lq_app_uH", "Lq", "µH", 1], ["inverter.battery_voltage_V", "Vbat", "V", 1],
];

function loadLayout() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(LAYOUT_KEY)) || {}; } catch { /* default */ }
  const ids = CHARTS.map((c) => c.id);
  const order = (saved.order || []).filter((id) => ids.includes(id));
  ids.forEach((id) => order.includes(id) || order.push(id));
  return { order, collapsed: saved.collapsed || {} };
}

const fmt = (v, d) => (v === null || v === undefined || Number.isNaN(v) ? "—" : Number(v).toFixed(d));

export class RpmView {
  constructor(root, { toast }) {
    this.root = root;
    this.toast = toast;
    this.list = root.querySelector("#rpm-list");
    this.addSel = root.querySelector("#rpm-add");
    this.table = root.querySelector("#rpm-table");
    this.hint = root.querySelector("#rpm-hint");
    this.chartsEl = root.querySelector("#rpm-charts");
    this.sessions = new Map();    // session id -> pulls (from /pulls), in load order
    this.entries = new Map();     // session id -> listing entry (setup, pulls_n)
    this.selected = new Map();    // "session#n" -> {sid, pull, slot}
    this.plots = [];
    this.heads = [];              // per chart: element holding the values at the cursor
    this.xs = [];
    this.cursorIdx = null;
    this.open = false;
    this.layout = loadLayout();
    this.maxPanel = null;         // the maximized chart element, if any
    this.hoverPanel = null;
    this.addSel.addEventListener("change", () => {
      const sid = this.addSel.value;
      this.addSel.value = "";
      if (sid) this.addSession(sid, true);
    });
    root.querySelector("#rpm-fold").addEventListener("click", () => this.fold(!root.classList.contains("folded")));
    this.fold(localStorage.getItem(FOLD_KEY) === "1", false);
    new ResizeObserver(() => this.open && this.resize()).observe(this.chartsEl);
    window.addEventListener("resize", () => this.maxPanel && this.resize());
  }

  // ---- open / close ----------------------------------------------------------------

  async show() {
    this.open = true;
    this.root.hidden = false;
    await this.loadEntries();
    if (state.sessionId && !this.sessions.has(state.sessionId)) await this.addSession(state.sessionId, true);
    this.render();
  }

  hide() {
    this.restore();
    this.open = false;
    this.root.hidden = true;
    this.plots.forEach((p) => p.destroy());
    this.plots = [];
  }

  /** A new session was opened in the main view: start again from its pulls. */
  reset() {
    this.sessions.clear();
    this.selected.clear();
    if (this.open) this.show();
  }

  /** The setup of a session was edited: relabel its pulls. */
  setupChanged(sid, setup) {
    const e = this.entries.get(sid);
    if (e) e.setup = Object.keys(setup).length ? setup : null;
    if (this.open) { this.fillAddMenu(); this.renderList(); this.renderLegends(); this.renderTable(); }
  }

  fold(on, save = true) {
    this.root.classList.toggle("folded", on);
    const b = this.root.querySelector("#rpm-fold");
    b.textContent = on ? "▶" : "◀";
    b.title = on ? "Desplegar la lista de pasadas" : "Plegar esta columna";
    if (save) localStorage.setItem(FOLD_KEY, on ? "1" : "0");
    if (this.open) requestAnimationFrame(() => this.resize());
  }

  // ---- data ---------------------------------------------------------------------------

  async loadEntries() {
    try {
      const { sessions } = await api.sessions();
      this.entries = new Map(sessions.map((s) => [s.id, s]));
    } catch { /* keep what we had */ }
    this.fillAddMenu();
  }

  label(sid) { return sessionLabel(this.entries.get(sid) || { id: sid }); }

  /** Second line under the name: date, + setup when the name is the user's. */
  sublabel(sid) {
    const e = this.entries.get(sid) || { id: sid };
    const parts = [dateLabel(sid)];
    if (e.setup?.name && setupSummary(e.setup)) parts.push(setupSummary(e.setup));
    return parts.join(" · ");
  }

  async addSession(sid, selectAll) {
    let res;
    try { res = await api.pulls(sid); } catch (err) { this.toast(`${sid}: ${err.message}`, true); return; }
    this.sessions.set(sid, res.pulls);
    if (!res.pulls.length) this.toast(`${this.label(sid)}: ninguna pasada a fondo (gas ≥ 90 % durante 1 s y +1000 rpm)`);
    if (selectAll) res.pulls.forEach((p) => this.select(sid, p, true));
    this.fillAddMenu();
    this.render();
  }

  removeSession(sid) {
    for (const [key, s] of this.selected) if (s.sid === sid) this.selected.delete(key);
    this.sessions.delete(sid);
    this.fillAddMenu();
    this.render();
  }

  select(sid, pull, on) {
    const key = `${sid}#${pull.n}`;
    if (!on) { this.selected.delete(key); return true; }
    if (this.selected.has(key)) return true;
    const used = new Set([...this.selected.values()].map((s) => s.slot));
    const slot = [...Array(SLOTS).keys()].map((i) => i + 1).find((s) => !used.has(s));
    if (!slot) { this.toast(`Como mucho ${SLOTS} pasadas a la vez: quita alguna`, true); return false; }
    this.selected.set(key, { sid, pull, slot });
    return true;
  }

  fillAddMenu() {
    const options = [...this.entries.values()].filter((s) => !this.sessions.has(s.id)).map((s) => {
      const named = s.setup?.name || setupSummary(s.setup);
      const extra = [named ? dateLabel(s.id) : "", s.pulls_n != null ? `${s.pulls_n} pasadas` : ""].filter(Boolean).join(" · ");
      return `<option value="${escapeHtml(s.id)}">${escapeHtml(sessionLabel(s))}${extra ? ` (${escapeHtml(extra)})` : ""}</option>`;
    });
    this.addSel.innerHTML = `<option value="">＋ Añadir pasadas de otra sesión…</option>` + options.join("");
  }

  // ---- render ---------------------------------------------------------------------------

  /** Selected pulls in a stable order: session load order, then pull number. */
  ordered() {
    const order = [...this.sessions.keys()];
    return [...this.selected.values()].sort((a, b) =>
      order.indexOf(a.sid) - order.indexOf(b.sid) || a.pull.n - b.pull.n);
  }

  pullName(s) { return `${this.label(s.sid)} · pasada ${s.pull.n}`; }

  render() {
    this.renderList();
    this.renderCharts();
    this.renderTable();
  }

  renderList() {
    const out = [];
    for (const [sid, pulls] of this.sessions) {
      out.push(`<div class="rpm-sess"><div class="name">${escapeHtml(this.label(sid))}<br><span class="dim">${escapeHtml(this.sublabel(sid))}</span></div>` +
        (sid === state.sessionId ? `<span class="tag">abierta</span>` : `<button class="small ghost" data-remove="${escapeHtml(sid)}" title="Quitar esta sesión">✕</button>`) +
        `</div>`);
      if (!pulls.length) out.push(`<div class="rpm-none">Ninguna pasada a fondo</div>`);
      for (const p of pulls) {
        const sel = this.selected.get(`${sid}#${p.n}`);
        out.push(`<label class="rpm-pull"${sel ? ` style="--c:${cssVar(`--s${sel.slot}`)}"` : ""}>
          <input type="checkbox" data-sid="${escapeHtml(sid)}" data-n="${p.n}" ${sel ? "checked" : ""}>
          <span class="sw"></span>
          <span class="what">Pasada ${p.n} · en ${fmtTime(p.t0, 0)}<br>
            <span class="dim">${Math.round(Math.max(0, p.rpm_start))} → ${Math.round(p.rpm_max)} rpm · Vbat ${fmt(p.vbat_start, 1)} V</span></span>
        </label>`);
      }
    }
    this.list.innerHTML = out.join("") || `<div class="rpm-none">Abre una sesión primero</div>`;
    this.list.querySelectorAll("input[data-sid]").forEach((box) => box.addEventListener("change", () => {
      const pull = this.sessions.get(box.dataset.sid).find((p) => String(p.n) === box.dataset.n);
      if (!this.select(box.dataset.sid, pull, box.checked)) box.checked = false;
      this.render();
    }));
    this.list.querySelectorAll("[data-remove]").forEach((b) =>
      b.addEventListener("click", () => this.removeSession(b.dataset.remove)));
  }

  /** Union of the rpm bins of every selected pull (the shared x axis). */
  grid() {
    const xs = new Set();
    for (const s of this.selected.values()) s.pull.rpm.forEach((r) => xs.add(r));
    return [...xs].filter((r) => r >= 0).sort((a, b) => a - b);
  }

  column(pull, signal, xs) {
    const at = new Map(pull.rpm.map((r, i) => [r, pull.series[signal]?.[i] ?? null]));
    return xs.map((x) => (at.has(x) ? at.get(x) : null));
  }

  renderCharts() {
    this.plots.forEach((p) => p.destroy());
    this.plots = [];
    this.heads = [];
    this.chartsEl.innerHTML = "";
    const sel = this.ordered();
    if (!sel.length) {
      this.chartsEl.innerHTML = `<div class="panel-empty">Marca alguna pasada en la lista de la izquierda.</div>`;
      this.hint.textContent = "";
      return;
    }
    this.hint.textContent = "Pasa el ratón por una gráfica: la tabla y la fila de valores de cada gráfica dan el dato de cada pasada a esas rpm.";
    this.xs = this.grid();
    this.cursorIdx = null;
    this.maxPanel = null;
    document.body.style.overflow = "";
    for (const def of this.layout.order.map((id) => CHARTS.find((c) => c.id === id))) {
      const el = document.createElement("article");
      el.className = "panel rpm-panel" + (this.layout.collapsed[def.id] ? " collapsed" : "");
      el.dataset.id = def.id;
      el.innerHTML = `<div class="panel-head"><span class="panel-title">${escapeHtml(def.title)}</span>
        <span class="panel-unit">${escapeHtml(def.unit)}${def.note ? ` · ${escapeHtml(def.note)}` : ""}</span>
        <div class="panel-tools">
          <button data-act="up" title="Subir">↑</button>
          <button data-act="down" title="Bajar">↓</button>
          <button data-act="collapse" title="Plegar / desplegar">▾</button>
          <button data-act="max" title="Pantalla completa (F). Esc para volver">⤢</button>
        </div></div>
        <div class="rpm-vals"></div><div class="panel-body"></div>`;
      el.querySelector(".panel-tools").addEventListener("click", (e) => {
        const act = e.target.closest("button")?.dataset.act;
        if (act) this.panelAction(el, act);
      });
      el.addEventListener("mouseenter", () => { this.hoverPanel = el; });
      el.addEventListener("mouseleave", () => { if (this.hoverPanel === el) this.hoverPanel = null; });
      this.chartsEl.appendChild(el);
      this.heads.push({ def, el: el.querySelector(".rpm-vals") });
      const series = [{ label: "rpm" }];
      const data = [this.xs];
      for (const s of sel) {
        for (const [signal, dash] of def.lines) {
          series.push({ label: this.pullName(s), stroke: cssVar(`--s${s.slot}`), width: dash ? 1.2 : 2,
            dash: dash ? [6, 4] : undefined, points: { show: false }, spanGaps: false });
          data.push(this.column(s.pull, signal, this.xs));
        }
      }
      const opts = {
        width: this.width(), height: this.height(el), legend: { show: false },
        cursor: { sync: { key: SYNC, setSeries: false }, drag: { x: false, y: false }, points: { show: false } },
        scales: { x: { time: false } },
        axes: [
          { stroke: C.ink2, font: FONT, size: 26, space: 80, grid: { stroke: C.grid, width: 1 }, ticks: { stroke: C.axis, width: 1, size: 4 },
            values: (u, vals) => vals.map((v) => `${v} rpm`) },
          { stroke: C.ink2, font: FONT, size: 58, grid: { stroke: C.grid, width: 1 }, ticks: { stroke: C.axis, width: 1, size: 4 } },
        ],
        series,
        hooks: { setCursor: [(u) => this.cursorAt(u.cursor.idx)] },
      };
      this.plots.push(new uPlot(opts, data, el.querySelector(".panel-body")));
    }
    this.cursorIdx = this.defaultIdx(sel);
    this.renderLegends();
    this.placeCursor();
  }

  /** Start at the highest rpm every selected pull reached: the comparison
   *  that matters (field weakening shows at the top). */
  defaultIdx(sel) {
    const top = Math.min(...sel.map((s) => Math.max(...s.pull.rpm)));
    for (let i = this.xs.length - 1; i >= 0; i--) if (this.xs[i] <= top) return i;
    return null;
  }

  placeCursor() {
    const u = this.plots[0];
    if (!u || this.cursorIdx === null) return;
    const x = this.xs[this.cursorIdx];
    requestAnimationFrame(() => u.setCursor({ left: u.valToPos(x, "x"), top: u.bbox.height / devicePixelRatio / 2 }));
  }

  cursorAt(idx) {
    // keep the last values when the mouse leaves the chart
    if (idx === null || idx === undefined || idx === this.cursorIdx) return;
    this.cursorIdx = idx;
    this.renderLegends();
    this.renderTable();
  }

  value(s, signal) {
    const rpm = this.cursorIdx === null ? null : this.xs[this.cursorIdx];
    const i = rpm === null ? -1 : s.pull.rpm.indexOf(rpm);
    return i < 0 ? null : s.pull.series[signal]?.[i];
  }

  /** Per chart: one chip per pull with its colour, name and value at the cursor. */
  renderLegends() {
    const sel = this.ordered();
    const rpm = this.cursorIdx === null ? null : this.xs[this.cursorIdx];
    for (const { def, el } of this.heads) {
      el.innerHTML = (rpm === null ? "" : `<span class="rpm-at">${rpm} rpm</span>`) + sel.map((s) => {
        const vals = def.lines.map(([signal]) => fmt(this.value(s, signal), def.d));
        const shown = rpm === null ? "" : def.lines.length > 1 ? `<b>${vals[0]}</b> <span class="dim">/ ${vals[1]}</span>` : `<b>${vals[0]}</b>`;
        return `<span class="rpm-chip" style="--c:${cssVar(`--s${s.slot}`)}"><span class="sw"></span>` +
          `<span class="who">${escapeHtml(this.pullName(s))}</span>${shown}</span>`;
      }).join("");
    }
  }

  renderTable() {
    const sel = this.ordered();
    if (!sel.length) { this.table.innerHTML = ""; return; }
    const rpm = this.cursorIdx === null ? null : this.xs[this.cursorIdx];
    const head = `<tr><th>${rpm === null ? "Valores a las rpm del cursor" : `A ${rpm}–${rpm + 50} rpm`}</th>` +
      COLUMNS.map(([, h, u]) => `<th>${h}${u ? ` <i>${u}</i>` : ""}</th>`).join("") + `</tr>`;
    const rows = sel.map((s) => {
      const cells = COLUMNS.map(([signal, , , d]) => `<td>${fmt(this.value(s, signal), d)}</td>`);
      return `<tr><td class="who" style="--c:${cssVar(`--s${s.slot}`)}"><span class="sw"></span>` +
        `<span><b>${escapeHtml(this.label(s.sid))}</b> · pasada ${s.pull.n}<br><span class="dim">${escapeHtml(this.sublabel(s.sid))}</span></span></td>${cells.join("")}</tr>`;
    });
    this.table.innerHTML = `<table>${head}${rows.join("")}</table>`;
  }

  // ---- move / fold / maximize (same buttons and keys as the main charts) ---------------

  panelAction(el, act) {
    const id = el.dataset.id;
    if (act === "max") this.toggleMax(el);
    else if (act === "collapse") {
      this.layout.collapsed[id] = el.classList.toggle("collapsed");
      this.saveLayout();
      if (!this.layout.collapsed[id]) requestAnimationFrame(() => this.resize());
    } else if (act === "up" || act === "down") {
      const order = this.layout.order;
      const i = order.indexOf(id);
      const j = i + (act === "up" ? -1 : 1);
      if (j < 0 || j >= order.length) return;
      [order[i], order[j]] = [order[j], order[i]];
      this.saveLayout();
      const y = el.getBoundingClientRect().top;
      this.renderCharts();
      // keep the moved chart under the mouse
      const moved = this.chartsEl.querySelector(`[data-id="${id}"]`);
      window.scrollBy(0, moved.getBoundingClientRect().top - y);
    }
  }

  saveLayout() { localStorage.setItem(LAYOUT_KEY, JSON.stringify(this.layout)); }

  toggleMax(el) {
    if (this.maxPanel && this.maxPanel !== el) this.toggleMax(this.maxPanel);
    const on = el.classList.toggle("maximized");
    this.maxPanel = on ? el : null;
    document.body.style.overflow = on ? "hidden" : "";
    requestAnimationFrame(() => this.resize());
  }

  /** Esc: leave full screen. True when there was something to restore. */
  restore() {
    if (!this.maxPanel) return false;
    this.toggleMax(this.maxPanel);
    return true;
  }

  /** F: the chart under the mouse, or the maximized one. */
  maxUnderMouse() {
    const el = this.hoverPanel || this.maxPanel;
    if (el) this.toggleMax(el);
  }

  plotEl(u) { return u.root.closest(".rpm-panel"); }

  height(el) {
    if (!el.classList.contains("maximized")) return HEIGHT;
    const used = el.querySelector(".panel-head").offsetHeight + el.querySelector(".rpm-vals").offsetHeight;
    return Math.max(200, window.innerHeight / tvZoom - used - 30);
  }

  width(el) {
    return el?.classList.contains("maximized") ? Math.max(300, el.clientWidth - 32) : Math.max(300, this.chartsEl.clientWidth);
  }

  resize() {
    this.plots.forEach((p) => {
      const el = this.plotEl(p);
      p.setSize({ width: this.width(el), height: this.height(el) });
    });
    this.placeCursor();
  }
}
