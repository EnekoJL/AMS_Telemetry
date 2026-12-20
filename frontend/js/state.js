// Shared state + a tiny event bus. Nothing here touches the DOM.
export const state = {
  sessionId: null,
  meta: null,          // /api/sessions/{id} response
  catalog: new Map(),  // channel id -> catalog entry
  duration: 0,
  view: { t0: 0, t1: 0 },
  cursorT: null,
  laps: null,          // /laps response: {gate, laps, summary}
  selectedLap: null,   // lap object or null (whole session)
};

/** Modo tele scale (js/tv_boot.js): the page has CSS zoom, so window sizes,
 *  mouse positions and getBoundingClientRect are in zoomed pixels; divide by
 *  this to get the CSS pixels styles and layout use. 1 = off. */
export const tvZoom = window.AMS_TV_ZOOM || 1;

const bus = new EventTarget();
export const on = (type, fn) => bus.addEventListener(type, (e) => fn(e.detail));
export const emit = (type, detail) => bus.dispatchEvent(new CustomEvent(type, { detail }));

const MIN_SPAN_S = 0.2;

/** Sets the visible time window (clamped to the session) and tells everyone. */
export function setView(t0, t1) {
  const d = state.duration;
  let span = Math.max(Math.min(t1 - t0, d), MIN_SPAN_S);
  let a = Math.max(0, Math.min(t0, d - span));
  const b = Math.min(d, a + span);
  a = Math.max(0, b - span);
  if (a === state.view.t0 && b === state.view.t1) return;
  state.view = { t0: a, t1: b };
  emit("view", state.view);
}

export function setCursor(t, source) {
  state.cursorT = t;
  emit("cursor", { t, source });
}
