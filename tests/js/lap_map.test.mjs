// Host check of the mini map geometry (frontend/js/lap_map.js); run by tests/test_frontend_js.py.
import assert from "node:assert/strict";
import { projectTrack } from "../../frontend/js/lap_map.js";

const box = { width: 260, maxHeight: 190, pad: 10 };
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} != ${b}`);

// a straight ridden north, with a GPS gap in the middle
const lat = [0, null, 0.01], lon = [0, null, 0];
const north = projectTrack(lat, lon, 0, box);
assert.equal(north.points[1], null);
near(north.height, 190);
assert.ok(north.points[2][1] < north.points[0][1], "north is up");

// turned 90 degrees clockwise, like the CSS rotate() of the main map: north points right
const right = projectTrack(lat, lon, 90, box);
near(right.points[0][0], 10);
near(right.points[2][0], 250);
near(right.points[0][1], right.points[2][1]);
near(right.height, 20);                      // a horizontal track gets a low box

// the other way: north points left; east of it stays on top
const left = projectTrack([0, 0.01, 0.01], [0, 0, 0.001], -90, box);
assert.ok(left.points[1][0] < left.points[0][0] && left.points[2][1] < left.points[1][1]);

for (const deg of [0, 30, 77, 180, -135]) {
  const p = projectTrack([41, 41.004, 41.002], [-5, -4.996, -4.999], deg, box);
  for (const [x, y] of p.points) assert.ok(x > 9.99 && x < 250.01 && y > 9.99 && y < p.height - 9.99);
}
console.log("ok");
