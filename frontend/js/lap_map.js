// Geometry of the Comparar vueltas mini map (no DOM: checked by tests/js/lap_map.test.mjs).

/** Track points -> SVG points, turned like the main map (deg clockwise on
 *  screen, 0 = north up) and fitted into `width`; the height follows the
 *  track, up to maxHeight. Points without GPS (null) stay null. */
export function projectTrack(lat, lon, deg, { width, maxHeight, pad }) {
  const lat0 = lat.find((v) => v !== null) ?? 0;
  const k = Math.cos((lat0 * Math.PI) / 180);
  const a = (deg * Math.PI) / 180;
  const turned = lat.map((la, i) => {
    if (la === null || lon[i] === null) return null;
    const x = lon[i] * k, y = -la;                       // screen axes: y grows downwards
    return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
  });
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const p of turned) {
    if (!p) continue;
    x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]);
    y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]);
  }
  const w = x1 - x0 || 1e-9, h = y1 - y0 || 1e-9;
  const s = Math.min((width - 2 * pad) / w, (maxHeight - 2 * pad) / h);
  const height = h * s + 2 * pad;
  const ox = (width - w * s) / 2;
  return { height, points: turned.map((p) => p && [ox + (p[0] - x0) * s, pad + (p[1] - y0) * s]) };
}
