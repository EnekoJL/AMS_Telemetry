// All panels: shared zoom (one time window for every chart), synced cursor,
// debounced re-fetch at the new resolution, maximize, hide / reorder.
import { ChartPanel } from "./chart_panel.js";
import { addCustomChart, layout, panelDef, removeCustomChart, renameCustomChart, saveLayout } from "./layout.js";
import { openPicker } from "./picker.js";
import { emit, on, setCursor, setView, state } from "./state.js";

const REFETCH_MS = 150;

export class Charts {
  constructor(container, { toast }) {
    this.container = container;
    this.toast = toast;
    this.panels = [];
    this.hoverPanel = null;
    this.maxPanel = null;
    this.syncKey = "ams";
    this.refetchTimer = null;
    this.resizeTimer = null;
    uPlot.sync(this.syncKey);
    on("view", () => this.applyView());
    new ResizeObserver(() => this.onResize()).observe(container);
  }

  build() {
    this.panels.forEach((p) => p.destroyPlot());
    this.panels = [];
    if (this.maxPanel) document.body.style.overflow = "";    // toggleMax had stopped the page
    this.maxPanel = null;
    this.container.innerHTML = "";
    for (const id of layout.order) {
      const def = panelDef(id);
      if (!def) continue;
      const panel = new ChartPanel(def, this);
      if (!def.custom && !panel.hasData()) continue;   // nothing recorded for it (e.g. GPS-only file)
      panel.el.hidden = !!layout.hidden[id];
      this.panels.push(panel);
      this.container.appendChild(panel.el);
    }
    this.panels.forEach((p) => p.buildPlot());
    this.scheduleRefetch(0);
  }

  visible() {
    return this.panels.filter((p) => !p.el.hidden && !p.el.classList.contains("collapsed"));
  }

  // ---- time window ----------------------------------------------------------

  applyView() {
    this.panels.forEach((p) => p.setXScale());
    this.scheduleRefetch();
  }

  scheduleRefetch(ms = REFETCH_MS) {
    clearTimeout(this.refetchTimer);
    this.refetchTimer = setTimeout(() => this.visible().forEach((p) => p.load()), ms);
  }

  zoom(a, b) { setView(Math.min(a, b), Math.max(a, b)); }
  resetZoom() { setView(0, state.duration); }

  pan(fraction) {
    const { t0, t1 } = state.view;
    const d = (t1 - t0) * fraction;
    setView(t0 + d, t1 + d);
  }

  zoomBy(factor) {
    const { t0, t1 } = state.view;
    const c = state.cursorT !== null && state.cursorT >= t0 && state.cursorT <= t1 ? state.cursorT : (t0 + t1) / 2;
    setView(c - (c - t0) * factor, c + (t1 - c) * factor);
  }

  // ---- cursor -----------------------------------------------------------------

  cursorMoved(t) { setCursor(t, "chart"); }

  /** Cursor set from outside (map click): bring t into view and draw the line. */
  showCursor(t) {
    const { t0, t1 } = state.view;
    if (t < t0 || t > t1) {
      const span = t1 - t0;
      setView(t - span / 2, t + span / 2);
    }
    setCursor(t, "map");
    requestAnimationFrame(() => this.visible().find((p) => p.plot)?.setCursorAt(t));
  }

  setValues(values) { this.panels.forEach((p) => p.setValues(values)); }

  /** Repaint without new data (laps or the selected lap changed). */
  redraw() { this.panels.forEach((p) => p.plot && p.plot.redraw(false, false)); }

  // ---- panel actions --------------------------------------------------------------

  panelAction(panel, act, button) {
    if (act === "max") this.toggleMax(panel);
    else if (act === "add") openPicker(document.getElementById("picker"), button, panel, () => panel.rebuild());
    else if (act === "hide" && panel.def.custom) this.removeCustom(panel);
    else if (act === "hide") this.setHidden(panel.def.id, true);
    else if (act === "up") this.move(panel.def.id, -1);
    else if (act === "down") this.move(panel.def.id, +1);
    else if (act === "collapse") {
      const collapsed = panel.el.classList.toggle("collapsed");
      layout.collapsed[panel.def.id] = collapsed;
      saveLayout();
      if (!collapsed) requestAnimationFrame(() => { panel.resize(); panel.load(); });
    }
  }

  /** New empty chart at the end, with the channel picker open. */
  addCustom() {
    const id = addCustomChart();
    const panel = new ChartPanel(panelDef(id), this);
    this.panels.push(panel);
    this.container.appendChild(panel.el);
    panel.buildPlot();
    panel.el.scrollIntoView({ behavior: "smooth", block: "center" });
    const button = panel.el.querySelector('[data-act="add"]');
    setTimeout(() => openPicker(document.getElementById("picker"), button, panel, () => panel.rebuild()), 250);
    emit("layout");
  }

  removeCustom(panel) {
    if (this.maxPanel === panel) this.toggleMax(panel);
    panel.destroyPlot();
    panel.el.remove();
    this.panels = this.panels.filter((p) => p !== panel);
    removeCustomChart(panel.def.id);
    emit("layout");
  }

  rename(panel) {
    const title = prompt("Nombre de la gráfica", panel.def.title);
    if (!title || !title.trim()) return;
    renameCustomChart(panel.def.id, title.trim());
    panel.def.title = title.trim();
    panel.el.querySelector(".panel-title").textContent = panel.def.title;
  }

  toggleMax(panel) {
    if (this.maxPanel && this.maxPanel !== panel) this.toggleMax(this.maxPanel);
    const on = panel.el.classList.toggle("maximized");
    this.maxPanel = on ? panel : null;
    document.body.style.overflow = on ? "hidden" : "";
    requestAnimationFrame(() => { panel.resize(); panel.load(); });
  }

  restore() {
    if (this.maxPanel) { this.toggleMax(this.maxPanel); return true; }
    return false;
  }

  panelUnderMouse() { return this.hoverPanel; }

  setHidden(id, hidden) {
    layout.hidden[id] = hidden;
    saveLayout();
    const panel = this.panels.find((p) => p.def.id === id);
    if (!panel) return;
    if (hidden && this.maxPanel === panel) this.toggleMax(panel);
    panel.el.hidden = hidden;
    if (!hidden) requestAnimationFrame(() => { panel.resize(); panel.load(); });
    emit("layout");
  }

  move(id, dir) {
    const order = layout.order;
    const i = order.indexOf(id);
    const shown = (pid) => this.panels.some((p) => p.def.id === pid && !p.el.hidden);
    let j = i + dir;
    while (j >= 0 && j < order.length && !shown(order[j])) j += dir;
    if (j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j], order[i]];
    saveLayout();
    order.forEach((pid) => {
      const p = this.panels.find((x) => x.def.id === pid);
      if (p) this.container.appendChild(p.el);
    });
    emit("layout");
  }

  onResize() {
    clearTimeout(this.resizeTimer);
    this.resizeTimer = setTimeout(() => {
      this.panels.forEach((p) => p.resize());
      this.scheduleRefetch();
    }, 80);
  }
}
