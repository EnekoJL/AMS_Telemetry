// Host check of the animation playback (frontend/js/ride.js); run by tests/test_frontend_js.py.
import assert from "node:assert/strict";
import { advance, playWindow, sampleRide } from "../../frontend/js/ride.js";

const ride = { t: [10, 11, 12, 13], x: [0, 10, null, 30], heading_deg: [null, 350, 10, null], lat0: 41 };
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);

near(sampleRide(ride, 10.5).x, 5);
assert.equal(sampleRide(ride, 11.5).x, null);              // GPS outage: no invented position
near(sampleRide(ride, 11.5).heading_deg, 0);               // 350 -> 10 through north
near(sampleRide(ride, 10).heading_deg, 350);               // not moving yet
near(sampleRide(ride, 13).heading_deg, 10);                // stopped: held
near(sampleRide(ride, 99).x, 30);                          // clamped
near(sampleRide(ride, 0).x, 0);
assert.equal(sampleRide({ t: [] }, 0), null);

const lap = playWindow(ride, { t0: 5, t1: 12.5 });
assert.deepEqual(lap, { t0: 10, t1: 12.5, loop: true });
near(advance(12, 0.1, 4, lap), 12.4);
near(advance(12.4, 0.1, 4, lap), 10);                      // the lap repeats
const all = playWindow(ride, null);
assert.equal(advance(12.9, 0.1, 1, all), null);            // the session stops at the end
near(advance(3, 0.1, 1, all), 10);
