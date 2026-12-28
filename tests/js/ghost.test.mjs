// Host check of the ghost lap (frontend/js/ghost.js); run by tests/test_frontend_js.py.
import assert from "node:assert/strict";
import { ghostAt, lapPath, placeKey, toFrameOf } from "../../frontend/js/ghost.js";

const near = (a, b, e = 1e-6) => assert.ok(Math.abs(a - b) < e, `${a} != ${b}`);
const ride = (v, t0 = 0, seconds = 200) => {                     // constant speed, one signal that is the place itself
  const t = Array.from({ length: seconds * 10 + 1 }, (_, i) => t0 + i / 10);
  const m = t.map((x) => (x - t0) * v);
  return { t, dist_m: m, road_m: m, x: m, y: t.map(() => 0), heading_deg: t.map(() => 90), place: m };
};

// 1000 m lap: this one at 20 m/s (50 s), the ghost at 25 m/s (40 s), each with its own clock
const me = ride(20), other = ride(25, 1000);
const mine = lapPath(me, { t0: 10, t1: 60 }, "road_m"), its = lapPath(other, { t0: 1010, t1: 1050 }, "road_m");
near(mine.length, 1000); near(its.length, 1000);
const g = ghostAt(mine, other, its, 35);                         // half way round
near(g.here.place - 250, 500);                                   // same place
near(g.now.place - 250, 625);                                    // same time
near(g.delta_s, 5);                                              // 25 s against 20 s: losing
near(g.ahead_m, 125);
near(ghostAt(mine, other, its, 10).delta_s, 0);
near(ghostAt(mine, other, its, 60).delta_s, 10);                 // the lap time difference
assert.equal(ghostAt(mine, other, its, 55).ahead_m, null);       // it has already crossed the line
near(ghostAt(its, me, mine, 1030).delta_s, -5);                  // and the other way round
near(ghostAt(its, me, mine, 1030).ahead_m, -100);
assert.equal(ghostAt(mine, other, its, 61), null);
assert.equal(ghostAt(mine, other, null, 35), null);

// it never goes back, holes are bridged, nothing usable = null
const noisy = ride(20);
noisy.road_m = noisy.road_m.map((m, i) => (i > 300 && i < 320 ? null : m - (i === 200 ? 30 : 0)));
const path = lapPath(noisy, { t0: 10, t1: 60 }, "road_m");
assert.ok(path.m.every((m, i) => !i || m >= path.m[i - 1]));
near(ghostAt(path, other, its, 31).delta_s, 21 - 420 / 25);
assert.equal(lapPath({ ...ride(20), road_m: undefined }, { t0: 10, t1: 60 }, "road_m"), null);
assert.equal(lapPath(ride(0), { t0: 10, t1: 60 }, "road_m"), null);

const at = (id, dx, extra = {}) => ({ circuit: id && { id, dx, dy: 0 }, road_m: [], ...extra });
assert.equal(placeKey(at("a", 0), at("a", 5)), "road_m");
assert.equal(placeKey(at("a", 0), at("b", 5)), "dist_m");
assert.equal(placeKey(at(null), at(null)), "dist_m");
assert.deepEqual(toFrameOf(at("a", 100), at("a", 40, { x: [1, null], y: [2, null] })).x, [61, null]);
const plain = { circuit: null, lat0: 41, lon0: 0, k_lon: 80000, k_lat: 110540 };
near(toFrameOf(plain, { ...plain, lon0: 0.001, x: [1], y: [2] }).x[0], 81);
