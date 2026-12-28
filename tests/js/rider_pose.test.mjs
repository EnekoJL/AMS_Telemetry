import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { bend, boneFrames, BONES, ELBOW_CLEAR, KNEE_CLEAR, riderMoves, riderPose, SIMPLE_BIKE, TEAM_BIKE, upOf } from "../../frontend/js/rider_pose.js";

const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const RIDER = new URL("../../frontend/vendor/rider/rider.glb", import.meta.url);
const near = (a, b, tol = 1e-6) => assert.ok(Math.abs(a - b) <= tol, `${a} != ${b}`);

const each = (step, fn) => {
  for (const bike of [TEAM_BIKE, SIMPLE_BIKE]) for (let hang = -1; hang <= 1; hang += step) for (let tuck = 0; tuck <= 1; tuck += 0.25)
    for (let lean = -50; lean <= 50; lean += 12.5) fn({ hang, tuck, lean }, bike);
};
const over = (p, lean) => { const u = upOf(lean); return p[1] * u[1] + p[2] * u[2]; };

test("bones keep their length and hands and feet stay on the bike in every posture", () => each(0.25, (move, bike) => {
  const p = riderPose(move, bike), at = JSON.stringify(move);
  for (const [name, s] of [["left", 1], ["right", -1]]) {
    const j = p.sides[name];
    near(dist(j.hip, j.knee), BONES.thigh);
    near(dist(j.knee, j.ankle), BONES.shin);
    near(dist(j.shoulder, j.elbow), BONES.upperArm);
    near(dist(j.elbow, j.hand), BONES.foreArm);
    assert.ok(dist(j.hand, [bike.hand[0], bike.hand[1], s * bike.hand[2]]) < 1e-6, `${name} hand off the bar: ${at}`);
    assert.ok(dist(j.ankle, [bike.peg[0], bike.peg[1], s * bike.peg[2]]) < 0.17, `${name} foot off the peg: ${at}`);
  }
}));

test("knees and elbows never go under the asphalt or the kerb, and move without jumps", () => {
  for (const hang of [0, 0.5, 1]) for (const g of [0, 0.05]) {
    let before = null;
    for (let lean = 0; lean <= 50; lean += 0.25) {
      const j = riderPose({ hang, lean, ground: { right: { knee: g, elbow: g } } }).sides.right;
      assert.ok(over(j.knee, lean) >= KNEE_CLEAR + g - 1e-9 && over(j.elbow, lean) >= ELBOW_CLEAR + g - 1e-9, `hang ${hang} lean ${lean}`);
      if (before) assert.ok(dist(j.knee, before.knee) < 0.03 && dist(j.elbow, before.elbow) < 0.03, `jump: hang ${hang} lean ${lean}`);
      before = j;
    }
  }
  assert.ok(riderPose({ hang: 1, lean: 42 }).sides.right.touch && !riderPose({ hang: 0, lean: 0 }).sides.right.touch);
});

test("no part of the suit, the sliders or the helmet goes under the asphalt", () => {
  const rider = readRider(RIDER);
  for (const [hang, lean] of [[1, 30], [1, 38], [1, 44], [1, 50], [0.5, 40], [-1, -44], [0, 25], [-0.6, 20]]) {
    const low = lowest(rider, boneFrames(riderPose({ hang, lean }), TEAM_BIKE, upOf(lean)), upOf(lean));
    assert.ok(low.height > -0.004, `hang ${hang} lean ${lean}: ${low.mesh} ${(low.height * 1000).toFixed(0)} mm`);
  }
});

test("the model is seen from outside: its faces are not inside out", () => {
  for (const { name, pos, normal, tri } of readRider(RIDER).meshes) {
    let good = 0;
    for (let i = 0; i < tri.length; i += 3) {
      const [a, b, c] = [0, 1, 2].map((k) => Array.from(pos.subarray(3 * tri[i + k], 3 * tri[i + k] + 3)));
      const u = b.map((v, k) => v - a[k]), w = c.map((v, k) => v - a[k]), n = [0, 1, 2].map((k) => normal[4 * tri[i] + k]);
      good += (u[1] * w[2] - u[2] * w[1]) * n[0] + (u[2] * w[0] - u[0] * w[2]) * n[1] + (u[0] * w[1] - u[1] * w[0]) * n[2] >= 0;
    }
    assert.ok(good > 0.97 * tri.length / 3, name);
  }
});

test("the rider is light enough for integrated graphics", () => {
  const triangles = readRider(RIDER).meshes.reduce((sum, m) => sum + m.tri.length / 3, 0);
  assert.ok(triangles < 90_000, `${triangles} triangles`);
});

test("upright the knees are against the tank and the helmet looks ahead, chin down", () => {
  for (const tuck of [0, 0.5, 1]) {
    const p = riderPose({ tuck }), head = boneFrames(p).head;
    assert.ok(p.sides.left.knee[2] < 0.2, `knee at ${p.sides.left.knee[2]} m, tuck ${tuck}`);
    assert.ok(head.y[0] < -0.2 && head.y[1] > 0.9, `helmet up ${head.y}`);          // its top leans to the nose of the bike
  }
});

/** Height of the lowest vertex of the skinned model over the asphalt. */
function lowest({ doc, bones, meshes }, frames, up) {
  let out = { height: Infinity };
  for (const { name, bone, pos, joints, weights } of meshes) for (let i = 0; i < pos.length / 3; i++) {
    let h = 0;
    for (let k = 0; k < (joints ? 4 : 1); k++) {
      const w = joints ? weights[4 * i + k] / 255 : 1;
      if (!w) continue;
      const b = joints ? bones[joints[4 * i + k]] : bone, f = frames[b];
      let q = [pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]];
      if (joints) { const m = doc.nodes.find((n) => n.name === b).matrix, d = q.map((v, a) => v - m[12 + a]); q = [0, 4, 8].map((o) => d[0] * m[o] + d[1] * m[o + 1] + d[2] * m[o + 2]); }
      const at = f.p.map((v, a) => v + f.x[a] * q[0] + f.y[a] * q[1] + f.z[a] * q[2]);
      h += w * (at[1] * up[1] + at[2] * up[2]);
    }
    if (h < out.height) out = { height: h, mesh: name };
  }
  return out;
}

function readRider(url) {
  const file = readFileSync(url), size = file.readUInt32LE(12), doc = JSON.parse(file.subarray(20, 20 + size)), bin = Buffer.from(file.subarray(28 + size));
  const data = (k, Type, n) => { const a = doc.accessors[k], v = doc.bufferViews[a.bufferView]; return new Type(bin.buffer.slice(bin.byteOffset + v.byteOffset, bin.byteOffset + v.byteOffset + a.count * n * Type.BYTES_PER_ELEMENT)); };
  const meshes = doc.nodes.filter((n) => n.mesh !== undefined).map((n) => {
    const at = doc.meshes[n.mesh].primitives[0].attributes, own = doc.nodes.indexOf(n);
    return { name: n.name, bone: doc.nodes.find((o) => o.children?.includes(own))?.name, pos: data(at.POSITION, Float32Array, 3), normal: data(at.NORMAL, Int8Array, 4),
             tri: data(doc.meshes[n.mesh].primitives[0].indices, Uint32Array, 1),
             joints: at.JOINTS_0 && data(at.JOINTS_0, Uint8Array, 4), weights: at.JOINTS_0 && data(at.WEIGHTS_0, Uint8Array, 4) };
  });
  return { doc, bones: doc.skins[0].joints.map((k) => doc.nodes[k].name), meshes };
}

test("left and right corners are mirrored", () => {
  const r = riderPose({ hang: 0.8, tuck: 0.2 }), l = riderPose({ hang: -0.8, tuck: 0.2 });
  for (const k of ["knee", "elbow", "hip"]) r.sides.right[k].forEach((v, i) => near(v, i === 2 ? -l.sides.left[k][i] : l.sides.left[k][i]));
  near(r.head[2], -l.head[2]);
});

test("in a right corner the body goes to the right (-z) and the right knee opens", () => {
  const p = riderPose({ hang: 1 }), straight = riderPose({});
  assert.ok(p.pelvis[2] < -0.1 && p.head[2] < p.pelvis[2]);
  assert.ok(p.sides.right.knee[2] < straight.sides.right.knee[2] - 0.1);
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
