// "+" on a chart: pick any recorded channel to add to it. Channels with the
// chart's unit share its axis; one other unit gets a right-hand axis; more
// than two units in one chart are not offered (unreadable).
import { escapeHtml } from "./format.js";
import { extraChannels, toggleExtra } from "./layout.js";
import { state, tvZoom } from "./state.js";
import { unitFits } from "./units.js";

const TABLE_NAMES = {
  inverter: "Inversor (Sevcon)", bms: "BMS", gps: "GPS", adc: "Sensores", logger_stats: "Logger SD",
  ivt: "IVT-S", bms_status: "Estado BMS", gps_status: "Estado GPS", suspension: "Suspensión", pump: "Bomba", health: "Sistema",
};

export function openPicker(pop, anchor, panel, onChange) {
  const own = new Set(panel.def.series.map((s) => s.ch));
  const render = (filter = "") => {
    const units = panel.units();
    const extras = new Set(extraChannels(panel.def.id));
    const q = filter.trim().toLowerCase();
    const rows = [...state.catalog.values()]
      .filter((c) => c.available && !own.has(c.id))
      .filter((c) => !q || `${c.label} ${c.id} ${c.unit}`.toLowerCase().includes(q))
      .sort((a, b) => a.id.localeCompare(b.id));
    const groups = new Map();
    rows.forEach((c) => (groups.get(c.table) || groups.set(c.table, []).get(c.table)).push(c));
    const body = [...groups.entries()].map(([table, list]) => `
      <div class="pick-group">${escapeHtml(TABLE_NAMES[table] || table)}</div>` + list.map((c) => {
        const on = extras.has(c.id);
        const blocked = !on && !unitFits(units, c.unit);
        return `<label class="row pick${blocked ? " blocked" : ""}" title="${blocked ? "Esta gráfica ya tiene dos unidades" : escapeHtml(c.id)}">
          <input type="checkbox" data-ch="${escapeHtml(c.id)}" ${on ? "checked" : ""} ${blocked ? "disabled" : ""}>
          <span>${escapeHtml(c.label)}</span><span class="size">${escapeHtml(c.unit)}</span></label>`;
      }).join("")).join("");
    pop.querySelector(".pick-list").innerHTML = body || `<div class="row dim">Ningún canal coincide</div>`;
  };
  pop.innerHTML = `<div class="pick-head">Añadir datos a «${escapeHtml(panel.def.title)}»</div>
    <input class="pick-search" type="search" placeholder="Buscar canal (celda 7, ntc, rpm…)" autocomplete="off">
    <div class="pick-list"></div>
    <div class="row dim small">Con otra unidad se añade un eje a la derecha.</div>`;
  const r = anchor.getBoundingClientRect();
  pop.style.top = `${Math.min(r.bottom / tvZoom + 6, window.innerHeight / tvZoom - 420)}px`;
  pop.style.right = `${Math.max(8, (window.innerWidth - r.right) / tvZoom)}px`;
  pop.hidden = false;
  const search = pop.querySelector(".pick-search");
  search.addEventListener("input", () => render(search.value));
  pop.querySelector(".pick-list").addEventListener("change", (e) => {
    const ch = e.target.dataset.ch;
    if (!ch) return;
    toggleExtra(panel.def.id, ch);
    onChange();
    render(search.value);
  });
  render();
  search.focus();
}
