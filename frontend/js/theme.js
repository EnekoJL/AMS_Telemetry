// Light / dark theme. The colours live in css/viewer.css; the canvases (uPlot)
// need them as values, so C holds the current ones and is refilled on a change.
import { emit } from "./state.js";

const css = getComputedStyle(document.documentElement);
export const cssVar = (name) => css.getPropertyValue(name).trim();

export const C = {};
function readColors() {
  Object.assign(C, {
    surface: cssVar("--deck"), ink2: cssVar("--ink-2"), ink3: cssVar("--ink-3"), grid: cssVar("--line-soft"), axis: cssVar("--line"),
    warning: cssVar("--warning"), critical: cssVar("--critical"), cell: cssVar("--cell"), lapBand: cssVar("--lap-band"),
  });
}
readColors();

/** Switch and remember it; "theme" tells the charts to redraw. */
export function toggleTheme() {
  const theme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("ams.theme", theme); } catch { /* private window */ }
  readColors();
  emit("theme", theme);
}
