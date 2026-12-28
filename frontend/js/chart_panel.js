// One panel = header (title, channel chips, tools) + one uPlot chart.
import { api } from "./api.js";
import { state, tvZoom } from "./state.js";
import { C, cssVar } from "./theme.js";
import { enabledChannels, extraChannels, layout, saveLayout, setEnabledChannels, toggleExtra } from "./layout.js";
import { CELL_IDS, slotForExtra } from "./panels.js";
import { escapeHtml, fmtTime, fmtValue, limitClass, limitFor } from "./format.js";
import { unitFits, unitsOf, withAxis } from "./units.js";

// Whole pixels: uPlot scales only the integer part of a font size ("11.5px" -> "11.8px" at 150 %).
const FONT = '400 12px "IBM Plex Sans", "Segoe UI", sans-serif';
const DEFAULT_HEIGHT = 170;
const LIMIT_TAG = { motor_temp: "motor ", heatsink_temp: "disipador " };

const unitOf = (id) => state.catalog.get(id)?.unit ?? "";

export class ChartPanel {
  constructor(def, mgr) {
    this.def = def;
    this.mgr = mgr;
    this.plot = null;
    this.ids = [];
    this.abort = null;
    this.el = this.render();
  }

  // ---- what this panel shows ------------------------------------------------

  /** [{ch, color, dash, label, unit, available, extra}] for this session:
   *  the panel's own series, then the channels the user added (+). */
  seriesDefs() {
    const own = this.def.series;
    const extra = extraChannels(this.def.id).filter((ch) => !own.some((s) => s.ch === ch));
    const used = own.filter((s) => s.slot).map((s) => s.slot);
    const list = own.concat(extra.map((ch) => {
      const slot = slotForExtra(ch, used);
      used.push(slot);
      return { ch, slot, extra: true };
    }));
    return list.map((s) => {
      const c = state.catalog.get(s.ch);
      return {
        ...s,
        color: s.ref ? C.ink2 : cssVar(`--s${s.slot || 1}`),
        label: c ? c.label : s.ch,
        unit: c ? c.unit : "",
        available: !!(c && c.available),
      };
    });
  }

  hasData() {
    return this.seriesDefs().some((s) => s.available);
  }

  /** Units on screen, in order: the first is the left axis, the second the right one. */
  units() {
    return unitsOf(this.plotIds(), unitOf, this.def.unit);
  }

  scaleOf(id) {
    const units = this.units();
    return units.length > 1 && unitOf(id) === units[1] ? "y2" : "y";
  }

  plotIds() {
    const defs = this.seriesDefs().filter((s) => s.available);
    const enabled = enabledChannels(this.def);
    const ids = defs.filter((s) => s.extra || enabled.includes(s.ch)).map((s) => s.ch);
    if (this.def.cells28 && layout.cells28) {
      CELL_IDS.forEach((id) => state.catalog.get(id)?.available && ids.push(id));
    }
    return withAxis(ids, unitOf, this.def.unit);
  }

  // ---- DOM ------------------------------------------------------------------

  render() {
    const el = document.createElement("article");
    el.className = "panel";
    el.dataset.id = this.def.id;
    el.style.setProperty("--accent", `var(--d-${this.def.domain})`);
    if (layout.collapsed[this.def.id] ?? this.def.collapsed) el.classList.add("collapsed");
    el.innerHTML = `
      <div class="panel-head">
        <span class="panel-tick" aria-hidden="true"></span>
        <span class="panel-title"${this.def.custom ? ' title="Clic para cambiar el nombre" data-rename="1"' : ""}>${escapeHtml(this.def.title)}</span>
        <span class="panel-unit"></span>
        <div class="chips"></div>
        <div class="panel-tools">
          <button data-act="add" title="Añadir datos a esta gráfica">＋</button>
          <button data-act="up" title="Subir">↑</button>
          <button data-act="down" title="Bajar">↓</button>
          <button data-act="collapse" title="Plegar / desplegar">▾</button>
          <button data-act="max" title="Pantalla completa (F). Esc para volver">⤢</button>
          <button data-act="hide" title="${this.def.custom ? "Borrar esta gráfica" : "Ocultar (vuelve desde Gráficas)"}">✕</button>
        </div>
      </div>
      <div class="panel-body"></div>`;
    this.body = el.querySelector(".panel-body");
    this.head = el.querySelector(".panel-head");
    el.querySelector(".panel-tools").addEventListener("click", (e) => {
      const button = e.target.closest("button");
      if (button?.dataset.act) this.mgr.panelAction(this, button.dataset.act, button);
    });
    el.querySelector(".panel-title").addEventListener("click", () => this.def.custom && this.mgr.rename(this));
    this.renderChips(el);
    return el;
  }

  renderChips(el = this.el) {
    const units = this.units().filter((u) => u);
    el.querySelector(".panel-unit").textContent = units.length ? units.join(" y ") : "";
    const chips = el.querySelector(".chips");
    chips.innerHTML = "";
    const enabled = new Set(this.plotIds());
    for (const s of this.seriesDefs()) {
      if (!s.available && this.def.series.some((d) => d.ch === s.ch && d.onlyIfData)) continue;
      const b = document.createElement("button");
      b.className = "chip" + (enabled.has(s.ch) ? "" : " off") + (s.extra ? " extra" : "");
      b.dataset.ch = s.ch;
      b.disabled = !s.available && !s.extra;
      b.title = s.extra ? `${s.ch}: clic para quitarlo de la gráfica`
        : s.available ? `${s.ch}: clic para mostrar u ocultar` : "sin datos en esta grabación";
      b.style.setProperty("--c", s.color);
      b.innerHTML = `<span class="sw${s.dash ? " dash" : ""}"></span>${escapeHtml(s.label)}<span class="val">—</span>` +
        (s.extra ? `<span class="x" aria-hidden="true">✕</span>` : "");
      b.addEventListener("click", () => (s.extra ? this.removeExtra(s.ch) : this.toggleChannel(s.ch)));
      chips.appendChild(b);
    }
    if (this.def.cells28 && CELL_IDS.some((id) => state.catalog.get(id)?.available)) {
      const b = document.createElement("button");
      b.className = "chip" + (layout.cells28 ? "" : " off");
      b.style.setProperty("--c", C.cell);
      b.title = "Las 28 celdas (líneas finas grises; el nº de celda mín / máx está en Valores)";
      b.innerHTML = `<span class="sw"></span>28 celdas`;
      b.addEventListener("click", () => { layout.cells28 = !layout.cells28; saveLayout(); this.rebuild(); });
      chips.appendChild(b);
    }
  }

  removeExtra(ch) {
    toggleExtra(this.def.id, ch);
    this.rebuild();
  }

  toggleChannel(ch) {
    const enabled = enabledChannels(this.def).slice();
    const i = enabled.indexOf(ch);
    if (i < 0 && !unitFits(this.units(), unitOf(ch))) {
      this.mgr.toast("Esta gráfica ya tiene dos unidades: quita antes una", true);
      return;
    }
    if (i >= 0) enabled.splice(i, 1); else enabled.push(ch);
    setEnabledChannels(this.def.id, enabled);
    this.rebuild();
  }

  rebuild() {
    this.renderChips();
    this.buildPlot();
    this.load();
  }

  // ---- uPlot ----------------------------------------------------------------

  height() {
    if (this.el.classList.contains("maximized")) return Math.max(200, window.innerHeight / tvZoom - this.head.offsetHeight - 30);
    return this.def.height || DEFAULT_HEIGHT;
  }

  width() {
    return Math.max(300, this.body.clientWidth - 4);
  }

  buildPlot() {
    this.destroyPlot();
    this.ids = this.plotIds();
    this.body.innerHTML = "";
    if (this.def.custom && !this.seriesDefs().length) {
      this.body.innerHTML = `<div class="panel-empty">Gráfica vacía: pulsa ＋ para elegir qué datos mostrar.</div>`;
      return;
    }
    if (!this.hasData()) {
      this.body.innerHTML = `<div class="panel-empty">Sin datos en esta grabación</div>`;
      return;
    }
    if (!this.ids.length) {
      this.body.innerHTML = `<div class="panel-empty">Activa algún canal arriba o añade datos con ＋.</div>`;
      return;
    }
    const defs = new Map(this.seriesDefs().map((s) => [s.ch, s]));
    const series = [{}].concat(this.ids.map((id) => {
      const s = defs.get(id);
      const isCell = !s;
      return {
        label: s ? s.label : id, stroke: isCell ? C.cell : s.color, width: isCell ? 1 : 1.5, scale: this.scaleOf(id),
        dash: s && s.dash ? [6, 4] : undefined, points: { show: false }, spanGaps: false,
      };
    }));
    const units = this.units();
    const twoAxes = units.length > 1;
    const yAxis = (scale, side, unit) => ({
      scale, side, stroke: C.ink2, font: FONT, size: 58, ticks: { stroke: C.axis, width: 1, size: 4 },
      grid: { show: side === 3, stroke: C.grid, width: 1 },
      ...(twoAxes ? { label: unit, labelFont: FONT, labelSize: 16, labelGap: 2 } : {}),
    });
    const opts = {
      width: this.width(),
      height: this.height(),
      legend: { show: false },
      cursor: {
        sync: { key: this.mgr.syncKey, setSeries: false },
        drag: { x: true, y: false, setScale: false },
        // a dot on every line at the cursor: with the animation it shows where the bike is
        points: { size: 12, width: 2, fill: (u, i) => lineColor(u, i), stroke: () => C.surface },
        dataIdx: nearestValue,
        bind: { dblclick: () => null },
      },
      scales: { x: { time: false }, y: { range: padRange }, ...(twoAxes ? { y2: { range: padRange } } : {}) },
      axes: [
        { stroke: C.ink2, font: FONT, size: 26, grid: { stroke: C.grid, width: 1 }, ticks: { stroke: C.axis, width: 1, size: 4 },
          values: (u, vals) => vals.map((v) => fmtTime(v, u.scales.x.max - u.scales.x.min < 20 ? 1 : 0)) },
        yAxis("y", 3, units[0]),
        ...(twoAxes ? [yAxis("y2", 1, units[1])] : []),
      ],
      series,
      hooks: {
        setSelect: [(u) => {
          if (u.select.width > 3) {
            const a = u.posToVal(u.select.left, "x");
            const b = u.posToVal(u.select.left + u.select.width, "x");
            this.mgr.zoom(a, b);
          }
          u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
        }],
        setCursor: [(u) => {
          if (this.mgr.hoverPanel === this && u.cursor.left !== null && u.cursor.left >= 0) {
            this.mgr.cursorMoved(u.posToVal(u.cursor.left, "x"));
          }
        }],
        drawClear: [(u) => this.drawLaps(u)],
        draw: [(u) => this.drawLimits(u)],
      },
    };
    const empty = [[]].concat(this.ids.map(() => []));
    this.plot = new uPlot(opts, empty, this.body);
    this.plot.setScale("x", { min: state.view.t0, max: state.view.t1 });
    const over = this.plot.over;
    over.addEventListener("mouseenter", () => { this.mgr.hoverPanel = this; });
    over.addEventListener("mouseleave", () => { if (this.mgr.hoverPanel === this) this.mgr.hoverPanel = null; });
    over.addEventListener("dblclick", () => this.mgr.resetZoom());
  }

  destroyPlot() {
    if (this.abort) this.abort.abort();
    if (this.plot) this.plot.destroy();
    this.plot = null;
  }

  resize() {
    if (this.plot) this.plot.setSize({ width: this.width(), height: this.height() });
  }

  /** Fetch the visible window at ~2 points per pixel and draw it. */
  async load() {
    if (!this.plot || !state.sessionId) return;
    if (this.abort) this.abort.abort();
    const ctrl = new AbortController();
    this.abort = ctrl;
    const { t0, t1 } = state.view;             // it can be zoomed again before the answer
    const n = Math.round(this.width());
    try {
      const res = await api.series(state.sessionId, this.ids, t0, t1, n, ctrl.signal);
      if (ctrl.signal.aborted || !this.plot) return;
      const tables = this.ids.map((id) => {
        const s = res.series[id];
        return s ? [s.t, s.v] : [[], []];
      });
      const data = uPlot.join(tables);
      this.plot.setData(data, false);
      this.setXScale();
    } catch (err) {
      if (err.name !== "AbortError") console.warn(this.def.id, err);
    }
  }

  setXScale() {
    if (this.plot) this.plot.setScale("x", { min: state.view.t0, max: state.view.t1 });
  }

  setCursorAt(t) {
    if (!this.plot) return;
    const left = this.plot.valToPos(t, "x");
    this.plot.setCursor({ left, top: this.plot.bbox.height / devicePixelRatio / 2 });
  }

  /** Chip values at the cursor (held values from /at). */
  setValues(values) {
    this.el.querySelectorAll(".chip[data-ch]").forEach((chip) => {
      const id = chip.dataset.ch;
      const v = values ? values[id] : null;
      const c = state.catalog.get(id);
      const val = chip.querySelector(".val");
      val.textContent = fmtValue(v, id, c ? c.unit : "");
      val.className = "val " + limitClass(id, v);
    });
  }

  // ---- laps: boundaries + selected lap band (under the series) ---------------

  drawLaps(u) {
    const report = state.laps;
    if (!report || !report.laps.length) return;
    const ctx = u.ctx;
    const { left, top, width, height } = u.bbox;
    const px = devicePixelRatio;
    const xmin = u.scales.x.min, xmax = u.scales.x.max;
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, width, height);
    ctx.clip();
    const sel = state.selectedLap;
    if (sel && sel.t1 > xmin && sel.t0 < xmax) {
      const x0 = u.valToPos(Math.max(sel.t0, xmin), "x", true), x1 = u.valToPos(Math.min(sel.t1, xmax), "x", true);
      ctx.fillStyle = C.lapBand;
      ctx.fillRect(x0, top, x1 - x0, height);
    }
    ctx.font = `500 ${10.5 * px}px "IBM Plex Sans", "Segoe UI", sans-serif`;
    ctx.textAlign = "left";
    for (const lap of report.laps) {
      if (lap.kind === "out" || lap.t0 <= xmin || lap.t0 >= xmax) continue;
      const x = Math.round(u.valToPos(lap.t0, "x", true)) + 0.5;
      ctx.strokeStyle = C.axis;
      ctx.lineWidth = px;
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(x, top);
      ctx.lineTo(x, top + height);
      ctx.stroke();
      ctx.fillStyle = C.ink3;
      ctx.fillText(lap.kind === "lap" ? `V${lap.n}` : "entrada", x + 4 * px, top + 12 * px);
    }
    ctx.restore();
  }

  // ---- limit lines ------------------------------------------------------------

  drawLimits(u) {
    const ctx = u.ctx;
    const { left, top, width, height } = u.bbox;

    const px = devicePixelRatio;
    const seen = new Set();
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, width, height);
    ctx.clip();
    ctx.font = `500 ${10.5 * px}px "IBM Plex Sans", "Segoe UI", sans-serif`;
    ctx.textAlign = "right";
    for (const id of this.ids) {
      const lim = limitFor(id);
      if (!lim || seen.has(lim.name)) continue;
      seen.add(lim.name);
      const scale = this.scaleOf(id);
      const ymin = u.scales[scale].min, ymax = u.scales[scale].max;
      if (ymin === null || ymax === null || ymin === undefined) continue;
      const inRange = (v) => v !== undefined && v > ymin && v < ymax;
      const tag = LIMIT_TAG[lim.name] || "";
      // faint band beyond the red limits
      ctx.fillStyle = "rgba(220, 60, 61, 0.07)";
      if (inRange(lim.red_hi)) {
        const y = u.valToPos(lim.red_hi, scale, true);
        ctx.fillRect(left, top, width, y - top);
      }
      if (inRange(lim.red_lo)) {
        const y = u.valToPos(lim.red_lo, scale, true);
        ctx.fillRect(left, y, width, top + height - y);
      }
      const lines = [
        ["amber_hi", C.warning, [6, 4], ""], ["amber_lo", C.warning, [6, 4], ""],
        ["red_hi", C.critical, [6, 4], ""], ["red_lo", C.critical, [6, 4], ""],
        ["trip_hi", C.ink2, [2, 3], "BMS_OK "], ["trip_lo", C.ink2, [2, 3], "BMS_OK "],
      ];
      for (const [key, color, dash, prefix] of lines) {
        const v = lim[key];
        if (!inRange(v)) continue;
        const y = Math.round(u.valToPos(v, scale, true)) + 0.5;
        ctx.strokeStyle = color;
        ctx.lineWidth = px;
        ctx.setLineDash(dash.map((d) => d * px));
        ctx.beginPath();
        ctx.moveTo(left, y);
        ctx.lineTo(left + width, y);
        ctx.stroke();
        ctx.fillStyle = color;
        ctx.fillText(`${prefix}${tag}${v}`, left + width - 4 * px, y - 3 * px);
      }
    }
    ctx.restore();
  }
}

const lineColor = (u, i) => { const s = u.series[i].stroke; return typeof s === "function" ? s(u, i) : s; };

/** Closest point with a value: the slow signals have holes between the fast ones. */
function nearestValue(u, seriesIdx, idx) {
  if (!seriesIdx || idx === null || idx === undefined) return idx;
  const ys = u.data[seriesIdx];
  if (ys[idx] !== null && ys[idx] !== undefined) return idx;
  for (let k = 1; k <= 40; k++) for (const i of [idx - k, idx + k]) if (ys[i] !== null && ys[i] !== undefined) return i;
  return idx;
}

/** y range with 6 % padding; flat lines get ±1. */
function padRange(u, min, max) {
  if (min === null || max === null) return [0, 1];
  if (min === max) return [min - 1, max + 1];
  const pad = (max - min) * 0.06;
  return [min - pad, max + pad];
}
