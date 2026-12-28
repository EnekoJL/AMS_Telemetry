// "Comparar vueltas" view: the laps of the open session overlaid against the
// metres from the finish line (backend /lapcompare). Every lap is scaled to
// the reference lap's length, so a corner sits at the same metre on every
// lap. The first chart is the time difference with the reference: it climbs
// where the lap loses time and drops where it gains. Colour = lap, line
// style = signal (continuous = measured, dashed = target). A mini map shows
// where on the track the cursor is.
import { api } from "./api.js";
import { escapeHtml, fmtLap } from "./format.js";
import { projectTrack } from "./lap_map.js";
import { layout } from "./layout.js";
import { state, tvZoom } from "./state.js";

const css = getComputedStyle(document.documentElement);
const cssVar = (name) => css.getPropertyValue(name).trim();
const C = { ink2: cssVar("--ink-2"), grid: cssVar("--line-soft"), axis: cssVar("--line"), ink3: cssVar("--ink-3") };
const FONT = '400 12px "IBM Plex Sans", "Segoe UI", sans-serif';
const HEIGHT = 170;
const SLOTS = 7;
const SYNC = "ams-lap";
const FOLD_KEY = "ams.lap.sideFolded";
const LAYOUT_KEY = "ams.lap.layout";
const DELTA = "delta_s";

const CHARTS = [
  { id: "delta", title: "Diferencia de tiempo", unit: "s", d: 2, lines: [[DELTA, false]],
    note: "frente a la referencia: sube = pierde tiempo ahí, baja = gana" },
  { id: "speed", title: "Velocidad", unit: "km/h", d: 0, lines: [["gps.speed_kmh", false]] },
  { id: "throttle", title: "Acelerador", unit: "%", d: 0, lines: [["inverter.throttle_pct", false]] },
  { id: "torque", title: "Par", unit: "Nm", d: 0, lines: [["inverter.torque_actual_Nm", false], ["inverter.torque_demand_Nm", true]],
    note: "continua = real, discontinua = pedido" },
  { id: "rpm", title: "RPM", unit: "rpm", d: 0, lines: [["inverter.rpm", false]] },
  { id: "ibat", title: "Corriente de batería", unit: "A", d: 0, lines: [["inverter.inverter_battery_current_A", false]],
    note: "negativa = regenera" },
  { id: "id", title: "Id", unit: "A", d: 0, lines: [["inverter.id_A", false], ["inverter.target_id_A", true]],
    note: "continua = real, discontinua = consigna; negativa = debilitando" },
  { id: "vbat", title: "Vbat", unit: "V", d: 1, lines: [["inverter.battery_voltage_V", false]] },
];

const COLUMNS = [
  [DELTA, "Diferencia", "s", 2], ["gps.speed_kmh", "Velocidad", "km/h", 0], ["inverter.throttle_pct", "Acelerador", "%", 0],
  ["inverter.torque_actual_Nm", "Par", "Nm", 0], ["inverter.rpm", "RPM", "", 0],
  ["inverter.inverter_battery_current_A", "I batería", "A", 0], ["inverter.id_A", "Id", "A", 0],
  ["inverter.battery_voltage_V", "Vbat", "V", 1],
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
const fmtSigned = (v, d) => (v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${Number(v).toFixed(d)}`);

export class LapView {
  constructor(root, { toast }) {
    this.root = root;
    this.toast = toast;
    this.list = root.querySelector("#lap-list");
    this.table = root.querySelector("#lap-table");
    this.hint = root.querySelector("#lap-hint");
    this.chartsEl = root.querySelector("#lap-charts");
    this.mapEl = root.querySelector("#lap-map");
    this.res = null;              // /lapcompare response of the open session
    this.sid = null;
    this.selected = new Map();    // lap n -> colour slot
    this.plots = [];
    this.heads = [];
    this.cursorIdx = null;
    this.open = false;
    this.layout = loadLayout();
    this.maxPanel = null;
    this.hoverPanel = null;
    root.querySelector("#lap-fold").addEventListener("click", () => this.fold(!root.classList.contains("folded")));
    this.fold(localStorage.getItem(FOLD_KEY) === "1", false);
    new ResizeObserver(() => this.open && this.resize()).observe(this.chartsEl);
    window.addEventListener("resize", () => this.maxPanel && this.resize());
  }

  // ---- open / close ----------------------------------------------------------------

  async show() {
    this.open = true;
    this.root.hidden = false;
    if (this.sid !== state.sessionId || !this.res) await this.load(null);
    this.render();
  }

  hide() {
    this.restore();
    this.open = false;
    this.root.hidden = true;
    this.plots.forEach((p) => p.destroy());
    this.plots = [];
  }

  /** A new session was opened in the main view. */
  reset() {
    this.res = null;
    this.sid = null;
    this.selected.clear();
    if (this.open) this.show();
  }

  fold(on, save = true) {
    this.root.classList.toggle("folded", on);
    const b = this.root.querySelector("#lap-fold");
    b.textContent = on ? "▶" : "◀";
    b.title = on ? "Desplegar la lista de vueltas" : "Plegar esta columna";
    if (save) localStorage.setItem(FOLD_KEY, on ? "1" : "0");
    if (this.open) requestAnimationFrame(() => this.resize());
  }

  // ---- data ---------------------------------------------------------------------------

  /** Every timed lap on the grid of reference lap `ref` (null = the server's choice). */
  async load(ref) {
    this.sid = state.sessionId;
    try {
      this.res = await api.lapCompare(this.sid, ref);
    } catch (err) {
      this.res = null;
      this.toast(err.message, true);
      return;
    }
    const keep = [...this.selected.keys()].filter((n) => this.lap(n));
    if (!keep.length) {
      // default: the reference and the two fastest laps of normal length after it
      const L = this.res.length_m;
      const others = this.res.laps.filter((l) => l.n !== this.res.ref_n && Math.abs(l.length_m - L) <= 0.1 * L)
        .sort((a, b) => a.time_s - b.time_s).slice(0, 2);
      keep.push(this.res.ref_n, ...others.map((l) => l.n));
    }
    if (!keep.includes(this.res.ref_n)) keep.unshift(this.res.ref_n);
    this.selected.clear();
    keep.forEach((n) => this.select(n, true));
  }

  lap(n) { return this.res?.laps.find((l) => l.n === n) || null; }

  select(n, on) {
    if (!on) { this.selected.delete(n); return true; }
    if (this.selected.has(n)) return true;
    const used = new Set(this.selected.values());
    const slot = [...Array(SLOTS).keys()].map((i) => i + 1).find((s) => !used.has(s));
    if (!slot) { this.toast(`Como mucho ${SLOTS} vueltas a la vez: quita alguna`, true); return false; }
    this.selected.set(n, slot);
    return true;
  }

  ordered() {
    return [...this.selected.keys()].sort((a, b) => a - b).map((n) => ({ n, slot: this.selected.get(n), lap: this.lap(n) }))
      .filter((s) => s.lap);
  }

  color(slot) { return cssVar(`--s${slot}`); }

  name(n) { return `Vuelta ${n}${n === this.res?.ref_n ? " (ref.)" : ""}`; }

  // ---- render ---------------------------------------------------------------------------

  render() {
    this.renderList();
    this.renderCharts();
    this.renderTable();
    this.renderMap();
  }

  renderList() {
    if (!this.res) {
      this.list.innerHTML = `<div class="cmp-none">Esta sesión no tiene vueltas completas para comparar.
        Revisa la meta en el resumen (Mover meta).</div>`;
      return;
    }
    const L = this.res.length_m;
    const isOdd = (l) => Math.abs(l.length_m - L) > 0.1 * L;     // cut lap: no best, no +time
    const best = Math.min(...this.res.laps.filter((l) => !isOdd(l)).map((l) => l.time_s));
    this.list.innerHTML = this.res.laps.map((l) => {
      const slot = this.selected.get(l.n);
      const isRef = l.n === this.res.ref_n;
      const odd = isOdd(l);
      return `<div class="lap-row${isRef ? " ref" : ""}">
        <label class="cmp-pull"${slot ? ` style="--c:${this.color(slot)}"` : ""}>
          <input type="checkbox" data-n="${l.n}" ${slot ? "checked" : ""} ${isRef ? "disabled" : ""}>
          <span class="sw"></span>
          <span class="what">Vuelta ${l.n} · <b class="num">${fmtLap(l.time_s)}</b>
            ${odd ? "" : l.time_s === best ? `<span class="tag-best">mejor</span>` : `<span class="dim num">+${(l.time_s - best).toFixed(2)}</span>`}<br>
            <span class="dim">${Math.round(l.length_m)} m${odd ? " · longitud rara (¿vuelta cortada?)" : ""}</span></span>
        </label>
        ${isRef ? `<span class="tag-ref" title="Las demás se comparan con esta">ref.</span>`
          : `<button class="small ghost" data-ref="${l.n}" title="Comparar las demás con esta vuelta">ref.</button>`}
      </div>`;
    }).join("");
    this.list.querySelectorAll("input[data-n]").forEach((box) => box.addEventListener("change", () => {
      if (!this.select(Number(box.dataset.n), box.checked)) box.checked = false;
      this.render();
    }));
    this.list.querySelectorAll("[data-ref]").forEach((b) => b.addEventListener("click", async () => {
      const n = Number(b.dataset.ref);
      this.select(n, true);
      await this.load(n);
      this.render();
    }));
  }

  column(lap, signal) { return signal === DELTA ? lap.delta_s : lap.series[signal] || []; }

  renderCharts() {
    this.plots.forEach((p) => p.destroy());
    this.plots = [];
    this.heads = [];
    this.chartsEl.innerHTML = "";
    const sel = this.ordered();
    if (!this.res || !sel.length) {
      this.chartsEl.innerHTML = `<div class="panel-empty">${this.res ? "Marca alguna vuelta en la lista de la izquierda." : ""}</div>`;
      this.hint.textContent = "";
      return;
    }
    this.hint.textContent = `Eje horizontal: metros desde la meta (cada vuelta ajustada a los ${Math.round(this.res.length_m)} m de la referencia, para que las curvas caigan en el mismo sitio). Pasa el ratón: la tabla y el mapa siguen al cursor.`;
    this.maxPanel = null;
    document.body.style.overflow = "";
    const xs = this.res.d;
    for (const def of this.layout.order.map((id) => CHARTS.find((c) => c.id === id))) {
      const el = document.createElement("article");
      el.className = "panel cmp-panel" + (this.layout.collapsed[def.id] ? " collapsed" : "");
      el.dataset.id = def.id;
      el.innerHTML = `<div class="panel-head"><span class="panel-title">${escapeHtml(def.title)}</span>
        <span class="panel-unit">${escapeHtml(def.unit)}${def.note ? ` · ${escapeHtml(def.note)}` : ""}</span>
        <div class="panel-tools">
          <button data-act="up" title="Subir">↑</button>
          <button data-act="down" title="Bajar">↓</button>
          <button data-act="collapse" title="Plegar / desplegar">▾</button>
          <button data-act="max" title="Pantalla completa (F). Esc para volver">⤢</button>
        </div></div>
        <div class="cmp-vals"></div><div class="panel-body"></div>`;
      el.querySelector(".panel-tools").addEventListener("click", (e) => {
        const act = e.target.closest("button")?.dataset.act;
        if (act) this.panelAction(el, act);
      });
      el.addEventListener("mouseenter", () => { this.hoverPanel = el; });
      el.addEventListener("mouseleave", () => { if (this.hoverPanel === el) this.hoverPanel = null; });
      this.chartsEl.appendChild(el);
      this.heads.push({ def, el: el.querySelector(".cmp-vals") });
      const series = [{ label: "m" }];
      const data = [xs];
      for (const s of sel) {
        const isRef = s.n === this.res.ref_n;
        for (const [signal, dash] of def.lines) {
          series.push({ label: this.name(s.n), stroke: this.color(s.slot), width: dash ? 1.2 : isRef ? 2.6 : 1.6,
            dash: dash ? [6, 4] : undefined, points: { show: false }, spanGaps: false });
          data.push(this.column(s.lap, signal));
        }
      }
      const opts = {
        width: this.width(), height: this.height(el), legend: { show: false },
        cursor: { sync: { key: SYNC, setSeries: false }, drag: { x: true, y: false }, points: { show: false } },
        scales: { x: { time: false } },
        axes: [
          { stroke: C.ink2, font: FONT, size: 26, space: 80, grid: { stroke: C.grid, width: 1 }, ticks: { stroke: C.axis, width: 1, size: 4 },
            values: (u, vals) => vals.map((v) => `${v} m`) },
          { stroke: C.ink2, font: FONT, size: 58, grid: { stroke: C.grid, width: 1 }, ticks: { stroke: C.axis, width: 1, size: 4 } },
        ],
        series,
        hooks: {
          setCursor: [(u) => this.cursorAt(u.cursor.idx)],
          setSelect: [(u) => this.zoomTo(u)],
        },
      };
      if (def.id === "delta") opts.hooks.drawAxes = [(u) => zeroLine(u)];
      const u = new uPlot(opts, data, el.querySelector(".panel-body"));
      u.over.addEventListener("dblclick", () => this.zoomAll());
      this.plots.push(u);
    }
    if (this.cursorIdx === null || this.cursorIdx >= xs.length) this.cursorIdx = 0;
    this.renderLegends();
    this.placeCursor();
  }

  /** Drag on a chart: the same metres on every chart. Double click: whole lap. */
  zoomTo(u) {
    if (u.select.width < 5) return;
    const a = u.posToVal(u.select.left, "x");
    const b = u.posToVal(u.select.left + u.select.width, "x");
    this.plots.forEach((p) => { p.setScale("x", { min: a, max: b }); p.setSelect({ width: 0, height: 0 }, false); });
  }

  zoomAll() {
    const xs = this.res.d;
    this.plots.forEach((p) => p.setScale("x", { min: xs[0], max: xs[xs.length - 1] }));
  }

  placeCursor() {
    const u = this.plots[0];
    if (!u || this.cursorIdx === null) return;
    const x = this.res.d[this.cursorIdx];
    requestAnimationFrame(() => u.setCursor({ left: u.valToPos(x, "x"), top: u.bbox.height / devicePixelRatio / 2 }));
  }

  cursorAt(idx) {
    if (idx === null || idx === undefined || idx === this.cursorIdx) return;
    this.cursorIdx = idx;
    this.renderLegends();
    this.renderTable();
    this.moveDot();
  }

  value(s, signal) {
    if (this.cursorIdx === null) return null;
    return this.column(s.lap, signal)[this.cursorIdx] ?? null;
  }

  atLabel() {
    return this.cursorIdx === null ? "" : `${Math.round(this.res.d[this.cursorIdx])} m`;
  }

  renderLegends() {
    const sel = this.ordered();
    for (const { def, el } of this.heads) {
      el.innerHTML = `<span class="cmp-at">${this.atLabel()}</span>` + sel.map((s) => {
        const vals = def.lines.map(([signal]) =>
          signal === DELTA ? fmtSigned(this.value(s, signal), def.d) : fmt(this.value(s, signal), def.d));
        const shown = def.lines.length > 1 ? `<b>${vals[0]}</b> <span class="dim">/ ${vals[1]}</span>` : `<b>${vals[0]}</b>`;
        return `<span class="cmp-chip" style="--c:${this.color(s.slot)}"><span class="sw"></span>` +
          `<span class="who">${escapeHtml(this.name(s.n))}</span>${shown}</span>`;
      }).join("");
    }
  }

  renderTable() {
    const sel = this.ordered();
    if (!this.res || !sel.length) { this.table.innerHTML = ""; return; }
    const head = `<tr><th>${this.cursorIdx === null ? "Valores en el cursor" : `A ${this.atLabel()} de la meta`}</th>` +
      COLUMNS.map(([, h, u]) => `<th>${h}${u ? ` <i>${u}</i>` : ""}</th>`).join("") + `</tr>`;
    const rows = sel.map((s) => {
      const cells = COLUMNS.map(([signal, , , d]) => {
        const v = this.value(s, signal);
        if (signal !== DELTA) return `<td>${fmt(v, d)}</td>`;
        const cls = v === null || s.n === this.res.ref_n ? "" : v > 0.005 ? "lose" : v < -0.005 ? "gain" : "";
        return `<td class="${cls}">${fmtSigned(v, d)}</td>`;
      });
      return `<tr><td class="who" style="--c:${this.color(s.slot)}"><span class="sw"></span>` +
        `<span><b>${escapeHtml(this.name(s.n))}</b> · ${fmtLap(s.lap.time_s)}</span></td>${cells.join("")}</tr>`;
    });
    this.table.innerHTML = `<table>${head}${rows.join("")}</table>`;
  }

  // ---- mini map ---------------------------------------------------------------------------

  renderMap() {
    const r = this.res;
    if (!r || !r.lat.length) { this.mapEl.innerHTML = ""; return; }
    const W = 260;
    const { points, height } = projectTrack(r.lat, r.lon, layout.mapRotation || 0, { width: W, maxHeight: 190, pad: 14 });
    this.points = points;
    const H = height.toFixed(1);
    let path = "";
    let pen = false;
    r.d.forEach((_, i) => {
      if (!points[i]) { pen = false; return; }
      const [x, y] = points[i];
      path += `${pen ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
      pen = true;
    });
    const ticks = [];
    for (let m = 250; m < r.length_m - 50; m += 250) {
      const i = Math.round(m / r.step_m);
      if (points[i]) {
        const [x, y] = points[i];
        const end = x > W - 28;          // no room on the right: label on the left
        ticks.push(`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="1.8" class="tick"/>` +
          `<text x="${(end ? x - 4 : x + 4).toFixed(1)}" y="${(y - 3).toFixed(1)}"${end ? ' text-anchor="end"' : ""}>${m}</text>`);
      }
    }
    const [sx, sy] = points[0] || [0, 0];
    this.mapEl.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Trazada de la vuelta de referencia">
      <path d="${path}" class="trace"/>${ticks.join("")}
      <rect x="${(sx - 4).toFixed(1)}" y="${(sy - 4).toFixed(1)}" width="8" height="8" class="finish"><title>Meta</title></rect>
      <circle id="lap-dot" r="5" class="dot" cx="${sx}" cy="${sy}"/></svg>
      <div class="dim">Vuelta de referencia; marcas cada 250 m. El punto sigue al cursor.</div>`;
    this.moveDot();
  }

  moveDot() {
    const dot = this.mapEl.querySelector("#lap-dot");
    const i = this.cursorIdx;
    if (!dot || i === null || !this.points?.[i]) return;
    const [x, y] = this.points[i];
    dot.setAttribute("cx", x.toFixed(1));
    dot.setAttribute("cy", y.toFixed(1));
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

  plotEl(u) { return u.root.closest(".cmp-panel"); }

  height(el) {
    if (!el.classList.contains("maximized")) return HEIGHT;
    const used = el.querySelector(".panel-head").offsetHeight + el.querySelector(".cmp-vals").offsetHeight;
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

/** Horizontal line at 0 s on the delta chart. */
function zeroLine(u) {
  const y = u.valToPos(0, "y", true);
  if (!Number.isFinite(y) || y < u.bbox.top || y > u.bbox.top + u.bbox.height) return;
  const ctx = u.ctx;
  ctx.save();
  ctx.strokeStyle = C.ink3;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(u.bbox.left, y);
  ctx.lineTo(u.bbox.left + u.bbox.width, y);
  ctx.stroke();
  ctx.restore();
}
