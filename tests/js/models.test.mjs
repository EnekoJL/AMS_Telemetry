// The rules without a page: late answers, units of a chart, laps to compare, the camera.
import assert from "node:assert/strict";
import { bestTime, cutLaps, defaultSelection, freeSlot, SLOTS } from "../../frontend/js/laps_model.js";
import { Latest } from "../../frontend/js/latest.js";
import { follow } from "../../frontend/js/ride.js";
import { unitFits, unitsOf, withAxis } from "../../frontend/js/units.js";

const requests = new Latest(), first = requests.next();
assert.ok(first());
const second = requests.next();
assert.ok(!first() && second());

// Ud / Uq (V) with the modulation (%) and an added temperature: the third unit has no axis
const unit = { ud: "V", uq: "V", mod: "%", motor: "°C" }, unitOf = (id) => unit[id];
assert.deepEqual(unitsOf(["ud", "mod", "motor"], unitOf, "V"), ["V", "%"]);
assert.deepEqual(withAxis(["ud", "uq", "mod", "motor"], unitOf, "V"), ["ud", "uq", "mod"]);
assert.deepEqual(withAxis(["ud", "motor"], unitOf, "V"), ["ud", "motor"]);
assert.deepEqual(unitsOf([], unitOf, undefined), []);            // empty custom chart: anything fits
assert.ok(unitFits([], "°C") && unitFits(["V"], "°C") && unitFits(["V", "°C"], "V"));
assert.ok(!unitFits(["V", "°C"], "%"));

// lap 1 is cut (short, so the fastest): never the best, whatever the reference is
const laps = [{ n: 1, time_s: 40 }, { n: 2, time_s: 62 }, { n: 3, time_s: 60 }, { n: 4, time_s: 61 }, { n: 5, time_s: 65 }];
const cut = cutLaps({ laps: [{ kind: "out", n: 0, cut: true }, { kind: "lap", n: 1, cut: true }, { kind: "lap", n: 2 }] });
assert.deepEqual([...cut], [1]);
assert.equal(cutLaps(null).size, 0);
assert.deepEqual(defaultSelection(laps, 3, cut), [3, 4, 2]);
assert.deepEqual(defaultSelection(laps, 1, cut), [1, 3, 4]);
assert.equal(bestTime(laps, cut), 60);
assert.equal(bestTime([laps[0]], cut), null);
assert.equal(freeSlot(new Set()), 1);
assert.equal(freeSlot(new Set([1, 3])), 2);
assert.equal(freeSlot(new Set(Array.from({ length: SLOTS }, (_, i) => i + 1))), null);

// four laps to either side: the camera follows smoothly, it never goes round the long way
for (const side of [1, -1]) {
  let camera = null, worst = 0;
  for (let i = 0; i <= 4 * 60 * 60; i++) {                       // 60 s per lap, 60 pictures a second
    const heading = (((side * i * 360) / 3600) % 360 + 360) % 360;
    const next = follow(camera, heading, camera === null ? 0 : 1 / 60);
    if (camera !== null) worst = Math.max(worst, Math.abs(((next - camera + 540) % 360) - 180));
    camera = next;
  }
  assert.ok(worst < 0.2, `turns ${worst} degrees in one picture`);
}
assert.equal(follow(10, 200, 0), 200);
console.log("ok");
