// "Modo tele" (key T): the same viewer, scaled up to be read on a TV across
// the box. ?tv=150 in the URL = 150 %; T cycles off / 150 / 175 / 200 %, so a
// window on the TV can be scaled while the laptop window stays normal.
// A classic script that runs before uPlot and Leaflet load: CSS zoom on the
// whole page, and devicePixelRatio scaled by the same factor so the chart
// canvases are drawn at the TV's resolution instead of being stretched.
(() => {
  const pct = Number(new URLSearchParams(location.search).get("tv")) || 0;
  const z = pct >= 100 && pct <= 300 ? pct / 100 : 1;
  window.AMS_TV_ZOOM = z;
  if (z === 1) return;
  document.documentElement.style.zoom = String(z);
  const real = Object.getOwnPropertyDescriptor(window, "devicePixelRatio")
    || Object.getOwnPropertyDescriptor(Window.prototype, "devicePixelRatio");
  Object.defineProperty(window, "devicePixelRatio", { configurable: true, get: () => real.get.call(window) * z });
})();
