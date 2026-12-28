// Panel order / visibility / channel toggles, added channels and custom
// charts, kept in localStorage.
import { PANELS } from "./panels.js";

const KEY = "amsviewer.layout.v1";

function defaults() {
  return { order: PANELS.map((p) => p.id), hidden: {}, collapsed: {}, channels: {}, seen: {}, extra: {}, custom: [],
           cells28: false, mapVisible: true, hudVisible: true, deckVisible: true };
}

const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const object = (v) => (isObject(v) ? v : {});
const lists = (v) => Object.fromEntries(Object.entries(object(v)).filter(([, ids]) => Array.isArray(ids)));

/** What was saved, without the parts that are not what they should be. */
function checked(saved) {
  const d = { ...defaults(), ...object(saved) };
  for (const k of ["hidden", "collapsed"]) d[k] = object(d[k]);
  for (const k of ["channels", "seen", "extra"]) d[k] = lists(d[k]);
  for (const k of ["order", "custom"]) if (!Array.isArray(d[k])) d[k] = [];
  d.custom = d.custom.filter((c) => isObject(c) && typeof c.id === "string" && typeof c.title === "string");
  return d;
}

function load() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "null");
    if (!saved) return defaults();
    const d = checked(saved);
    const known = new Set(PANELS.map((p) => p.id).concat(d.custom.map((c) => c.id)));
    const order = (isObject(saved) && Array.isArray(saved.order) ? saved.order : []).filter((id) => known.has(id));
    // Panels added later go right after their neighbour in PANELS (else at the end).
    PANELS.forEach((p, i) => {
      if (order.includes(p.id)) return;
      const after = i > 0 ? order.indexOf(PANELS[i - 1].id) : -1;
      order.splice(after >= 0 ? after + 1 : (i === 0 ? 0 : order.length), 0, p.id);
    });
    known.forEach((id) => order.includes(id) || order.push(id));   // custom charts
    return { ...d, order };
  } catch {
    return defaults();
  }
}

export const layout = load();
export const saveLayout = () => localStorage.setItem(KEY, JSON.stringify(layout));
export function resetLayout() {
  Object.assign(layout, defaults());
  saveLayout();
}

/** Panel definition by id: a fixed panel or a custom chart. */
export function panelDef(id) {
  const fixed = PANELS.find((p) => p.id === id);
  if (fixed) return fixed;
  const c = layout.custom.find((x) => x.id === id);
  return c ? { id: c.id, title: c.title, domain: "other", series: [], custom: true } : null;
}

const defaultOn = (panel) => panel.series.filter((s) => s.on !== false).map((s) => s.ch);

/** Enabled channel ids of a panel's own series: the saved toggles, plus any
 *  default-on series added to the panel after they were saved; else the defaults. */
export function enabledChannels(panel) {
  const saved = layout.channels[panel.id];
  if (!saved) return defaultOn(panel);
  // Toggles saved before `seen` existed: every series but the `added` ones was there.
  const seen = layout.seen[panel.id] || panel.series.filter((s) => !s.added).map((s) => s.ch);
  return saved.concat(defaultOn(panel).filter((ch) => !seen.includes(ch) && !saved.includes(ch)));
}

export function setEnabledChannels(panelId, ids) {
  layout.channels[panelId] = ids;
  const panel = PANELS.find((p) => p.id === panelId);
  if (panel) layout.seen[panelId] = panel.series.map((s) => s.ch);
  saveLayout();
}

/** Channels the user added to a panel. */
export const extraChannels = (panelId) => layout.extra[panelId] || [];

export function toggleExtra(panelId, ch) {
  const list = extraChannels(panelId).slice();
  const i = list.indexOf(ch);
  if (i >= 0) list.splice(i, 1); else list.push(ch);
  layout.extra[panelId] = list;
  saveLayout();
}

export function addCustomChart() {
  const n = layout.custom.reduce((m, c) => Math.max(m, Number(c.id.split("-")[1]) || 0), 0) + 1;
  const id = `custom-${n}`;
  layout.custom.push({ id, title: `Gráfica ${n}` });
  layout.order.push(id);
  saveLayout();
  return id;
}

export function removeCustomChart(id) {
  layout.custom = layout.custom.filter((c) => c.id !== id);
  layout.order = layout.order.filter((x) => x !== id);
  delete layout.extra[id];
  saveLayout();
}

export function renameCustomChart(id, title) {
  const c = layout.custom.find((x) => x.id === id);
  if (c) { c.title = title; saveLayout(); }
}
