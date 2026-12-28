// The ghost of the animation: another lap next to the one played (no DOM: checked
// by tests/js/ghost.test.mjs).
//
// Two readings of it: where it was at the same time since the line (the bike that is
// drawn), and what it did at the same place of the track (figures and time gap).
import { sampleRide } from "./ride.js";

/** A lap ready to look up: {t0, t1, m0, length, t[], m[]}, m = metres since the line,
 *  never going back. On a known circuit they are metres of road (road_m), the same for
 *  any line taken; elsewhere metres ridden. null = no usable path. */
export function lapPath(ride, lap, key) {
  const t = [], m = [];
  ride.t.forEach((at, i) => { if (at >= lap.t0 - 0.5 && at <= lap.t1 + 0.5 && ride[key]?.[i] != null) { t.push(at); m.push(ride[key][i]); } });
  if (t.length < 10) return null;
  const m0 = lookup(t, m, lap.t0);
  for (let i = 1; i < m.length; i++) m[i] = Math.max(m[i], m[i - 1]);
  const length = lookup(t, m, lap.t1) - m0;
  return length > 0 ? { t0: lap.t0, t1: lap.t1, m0, length, t, m } : null;
}

/** What the metres of both laps are measured with. */
export const placeKey = (a, b) => (a.circuit && a.circuit.id === b.circuit?.id && a.road_m && b.road_m ? "road_m" : "dist_m");

/** Value of ys at x (xs never goes down), held at the ends. */
function lookup(xs, ys, x) {
  let a = 0, b = xs.length - 1;
  if (x <= xs[a]) return ys[a];
  if (x >= xs[b]) return ys[b];
  while (b - a > 1) { const k = (a + b) >> 1; if (xs[k] < x) a = k; else b = k; }
  return ys[a] + ((ys[b] - ys[a]) * (x - xs[a])) / (xs[b] - xs[a] || 1);
}

/** The ghost when the bike is at t: {now, here, delta_s, ahead_m} or null.
 *  now = its sample at the same time of the lap; here = at the same place;
 *  delta_s > 0 = losing to it; ahead_m > 0 = it goes in front. */
export function ghostAt(path, ghostRide, ghostPath, t) {
  if (!path || !ghostPath || t < path.t0 || t > path.t1) return null;
  const done = (lookup(path.t, path.m, t) - path.m0) / path.length;
  const tNow = ghostPath.t0 + (t - path.t0);
  const tHere = Math.min(Math.max(lookup(ghostPath.m, ghostPath.t, ghostPath.m0 + done * ghostPath.length), ghostPath.t0), ghostPath.t1);
  return {
    now: sampleRide(ghostRide, tNow),
    here: sampleRide(ghostRide, tHere),
    delta_s: (t - path.t0) - (tHere - ghostPath.t0),
    // past its own line it is a lap ahead: no metres then
    ahead_m: tNow > ghostPath.t1 ? null : ((lookup(ghostPath.t, ghostPath.m, tNow) - ghostPath.m0) / ghostPath.length - done) * path.length,
  };
}

/** Another session drawn in the frame of this one (each has its own origin). */
export function toFrameOf(ride, other) {
  const [dx, dy] = ride.circuit && ride.circuit.id === other.circuit?.id
    ? [ride.circuit.dx - other.circuit.dx, ride.circuit.dy - other.circuit.dy]
    : [(other.lon0 - ride.lon0) * ride.k_lon, (other.lat0 - ride.lat0) * ride.k_lat];
  const move = (a, d) => a.map((v) => (v === null ? null : v + d));
  return { ...other, x: move(other.x, dx), y: move(other.y, dy) };
}
