// The little of a browser that the views need to be built in Node: elements that
// remember what they are given, and pictures (requestAnimationFrame) drawn by hand.

export function element() {
  const kids = new Map(), classes = new Set();
  const el = {
    hidden: false, style: {}, dataset: {}, innerHTML: "", textContent: "", value: "", listeners: {}, blurred: 0, clientWidth: 100, clientHeight: 100,
    querySelector(sel) { if (!kids.has(sel)) kids.set(sel, element()); return kids.get(sel); },
    querySelectorAll: () => [],
    setAttribute() {}, insertAdjacentHTML() {}, setPointerCapture() {},
    addEventListener(type, f) { el.listeners[type] = f; },
    classList: { toggle(c, on = !classes.has(c)) { if (on) classes.add(c); else classes.delete(c); return on; }, contains: (c) => classes.has(c), add: (c) => classes.add(c), remove: (c) => classes.delete(c) },
    blur() { el.blurred++; }, focus() {}, select() {},
    get elements() { return new Proxy({}, { get: () => element() }); },
    parentElement: { classList: { toggle() {} } },
  };
  return el;
}

const saved = new Map();
let frames = new Map(), lastFrame = 0;
globalThis.window = globalThis;
globalThis.addEventListener ??= () => {};
globalThis.document = { documentElement: { dataset: {} }, body: { style: {} }, addEventListener() {}, getElementById: element, querySelector: element };
globalThis.getComputedStyle = () => ({ getPropertyValue: () => "#3366ff" });
globalThis.localStorage = { getItem: (k) => saved.get(k) ?? null, setItem: (k, v) => saved.set(k, String(v)), removeItem: (k) => saved.delete(k) };
globalThis.ResizeObserver = class { observe() {} };
globalThis.requestAnimationFrame = (f) => { frames.set(++lastFrame, f); return lastFrame; };
globalThis.cancelAnimationFrame = (id) => frames.delete(id);

/** Draws one picture; returns how many callbacks were waiting for it. */
export function picture(now) {
  const list = [...frames.values()];
  frames = new Map();
  list.forEach((f) => f(now));
  return list.length;
}

/** An answer that comes when the test says so. */
export function pending() {
  const p = {};
  p.promise = new Promise((resolve, reject) => Object.assign(p, { resolve, reject }));
  return p;
}

export const settle = () => new Promise((r) => setTimeout(r, 5));
