// Playback of the ride (no DOM: checked by tests/js/ride.test.mjs). The server
// gives it on a fixed time grid (/motion); here it is read at any instant.

/** Ride at time t: every signal interpolated; null where there is no data.
 *  The heading goes the short way round, and is held while the bike is stopped. */
export function sampleRide(ride, t) {
  const n = ride.t.length;
  if (!n) return null;
  const f = Math.min(Math.max((t - ride.t[0]) / ((ride.t[n - 1] - ride.t[0]) / (n - 1 || 1)), 0), n - 1);
  const i = Math.min(Math.floor(f), Math.max(n - 2, 0)), k = f - i;
  const out = {};
  for (const key of Object.keys(ride)) {
    if (!Array.isArray(ride[key]) || key === "heading_deg") continue;
    const a = ride[key][i], b = i + 1 < n ? ride[key][i + 1] : a;
    out[key] = k === 0 ? a : k === 1 ? b : a === null || b === null ? null : a + (b - a) * k;     // null = no data
  }
  out.heading_deg = headingAt(ride.heading_deg, i, k);
  return out;
}

function headingAt(h, i, k) {
  const a = h[i], b = h[i + 1] ?? null;
  if (a !== null && b !== null) return (a + (((b - a + 540) % 360) - 180) * k + 360) % 360;
  if (a !== null) return a;
  for (let j = i; j >= 0; j--) if (h[j] !== null) return h[j];
  return h.find((v) => v !== null) ?? 0;          // before it first moves: the way it will leave
}

/** Time window to play: the selected lap (it repeats), else the whole session. */
export function playWindow(ride, lap) {
  const a = ride.t[0], b = ride.t[ride.t.length - 1];
  return lap ? { t0: Math.max(lap.t0, a), t1: Math.min(lap.t1, b), loop: true } : { t0: a, t1: b, loop: false };
}

/** Heading of the camera, turning after the bike. dt 0 (or no heading yet) = straight there. Always 0 to 360:
 *  without that, laps to the same side add up and it ends up turning the long way round. */
export function follow(camera, heading, dt) {
  if (camera === null || !dt) return heading;
  const diff = ((heading - camera + 540) % 360) - 180;
  return (camera + diff * (1 - Math.exp(-dt * 5)) + 360) % 360;
}

/** Next instant after dt real seconds; at the end it repeats or stops (null). */
export function advance(t, dt, rate, w) {
  const next = t + dt * rate;
  if (next < w.t1) return Math.max(next, w.t0);
  return w.loop ? w.t0 : null;
}
