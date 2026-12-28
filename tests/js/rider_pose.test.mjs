import test from "node:test";
import assert from "node:assert/strict";
import { bend, BONES, riderMoves, riderPose, SIMPLE_BIKE, TEAM_BIKE } from "../../frontend/js/rider_pose.js";

const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const near = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) <= tol, `${a} != ${b}`);

test("bones keep their length and hands and feet stay on the bike in every posture", () => {
  for (const bike of [TEAM_BIKE, SIMPLE_BIKE]) for (let hang = -1; hang <= 1; hang += 0.25) for (let tuck = 0; tuck <= 1; tuck += 0.25) {
    const p = riderPose({ hang, tuck }, bike);
    for (const [name, s] of [["left", 1], ["right", -1]]) {
      const j = p.sides[name];
      near(dist(j.hip, j.knee), BONES.thigh);
      near(dist(j.knee, j.ankle), BONES.shin);
      near(dist(j.shoulder, j.elbow), BONES.upperArm);
      near(dist(j.elbow, j.hand), BONES.foreArm);
      assert.ok(dist(j.hand, [bike.hand[0], bike.hand[1], s * bike.hand[2]]) < 1e-6, `${name} hand off the bar: hang ${hang} tuck ${tuck}`);
      assert.ok(dist(j.ankle, [bike.peg[0], bike.peg[1], s * bike.peg[2]]) < 0.16, `${name} foot off the peg: hang ${hang} tuck ${tuck}`);
    }
  }
});

test("left and right corners are mirrored", () => {
  const r = riderPose({ hang: 0.8, tuck: 0.2 }), l = riderPose({ hang: -0.8, tuck: 0.2 });
  for (const k of ["knee", "elbow", "hip"]) r.sides.right[k].forEach((v, i) => near(v, i === 2 ? -l.sides.left[k][i] : l.sides.left[k][i]));
  near(r.head[2], -l.head[2]);
});

test("in a right corner the body goes to the right (-z) and the right knee opens", () => {
  const p = riderPose({ hang: 1 }), straight = riderPose({});
  assert.ok(p.pelvis[2] < -0.1 && p.head[2] < p.pelvis[2]);
  assert.ok(p.sides.right.knee[2] < straight.sides.right.knee[2] - 0.15);
});

test("behind the screen the head is lower", () => {
  assert.ok(riderPose({ tuck: 1 }).head[1] < riderPose({ tuck: 0 }).head[1] - 0.1);
});

test("out of reach: the limb is straight, never broken", () => {
  const b = bend([0, 0, 0], [5, 0, 0], 1, 1, [0, 1, 0]);
  near(dist([0, 0, 0], b.joint), 1);
  near(dist(b.joint, b.end), 1);
});

const ride = (f) => { const t = Array.from({ length: 400 }, (_, i) => i / 20); return { t, ...f(t) }; };

test("the rider moves before the bike leans, sits up to brake and copes with holes", () => {
  const corner = riderMoves(ride((t) => ({ lean_deg: t.map((v) => (v > 10 ? 45 : 0)), speed_kmh: t.map(() => 90) })));
  assert.ok(corner.rider_hang[196] > 0.3 && corner.rider_hang[150] === 0 && corner.rider_hang[300] > 0.99);
  const brake = riderMoves(ride((t) => ({ lean_deg: t.map(() => 0), speed_kmh: t.map((v) => (v < 10 ? 160 : Math.max(160 - 25 * (v - 10), 0))) })));
  assert.ok(brake.rider_tuck[100] > 0.95 && brake.rider_tuck[250] < 0.1);
  const holes = riderMoves(ride((t) => ({ lean_deg: t.map(() => null), speed_kmh: t.map(() => null) })));
  assert.ok(holes.rider_hang.every((v) => v === 0) && holes.rider_tuck.every((v) => v === 0));
});
