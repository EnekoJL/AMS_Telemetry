// Posture of the dummy rider (no DOM, no three.js: checked by tests/js/rider_pose.test.mjs).
// The rider is NOT recorded: this is what a rider would roughly do with the lean, the
// speed and the acceleration of the ride. Hands and feet never leave the bike.
//
// Bike axes, metres: x to the tail, y up from the ground, z to the rider's left.

/** Where the body touches the bike; sides are mirrored in z. */
export const TEAM_BIKE = { seat: [0.51, 0.85, 0], hand: [-0.105, 0.85, 0.265], peg: [0.545, 0.40, 0.225] };
export const SIMPLE_BIKE = { seat: [0.2, 1.0, 0], hand: [-0.42, 0.97, 0.25], peg: [0.3, 0.42, 0.2] };

export const BONES = { thigh: 0.42, shin: 0.41, upperArm: 0.29, foreArm: 0.27, spine: 0.45 };
export const KNEE_CLEAR = 0.093, ELBOW_CLEAR = 0.07;     // joint to the outside of the slider / elbow, m
const HIP_HALF = 0.1, SHOULDER_HALF = 0.175;
const FULL_LEAN = 38;                 // from here the rider hangs off all the way
const LEAD_S = 0.3;                   // moves this much before the bike leans
const HANG_S = 0.35, TUCK_S = 0.3;    // and takes this long (sigma)
/** Posture in which the body mesh (vendor/rider/rider.glb) is modelled. */
export const REST = { hang: 0, tuck: 0.4 };

const RAD = Math.PI / 180;
const add = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const sub = (a, b) => add(a, b, -1);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const len = (a) => Math.hypot(...a);
const unit = (a) => { const l = len(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const smooth = (v, a, b) => { const k = clamp((v - a) / (b - a), 0, 1); return k * k * (3 - 2 * k); };

/** Up from the asphalt, seen from a bike leaning lean_deg (+ = right). */
export const upOf = (lean_deg) => [0, Math.cos(lean_deg * RAD), Math.sin(lean_deg * RAD)];

/** Knee or elbow between a and b (bones la, lb) on the side of `pole`. If b is out of
 *  reach the limb is straight and `end` is as near as it gets. With `floor` ({up, min})
 *  the joint turns about the line a-b just enough to stay `min` metres over the asphalt. */
export function bend(a, b, la, lb, pole, floor) {
  const ab = sub(b, a), dir = unit(ab), d = clamp(len(ab), Math.abs(la - lb) + 1e-3, la + lb - 1e-3);
  const along = (la * la - lb * lb + d * d) / (2 * d), r = Math.sqrt(Math.max(la * la - along * along, 0));
  const centre = add(a, dir, along);
  let side = unit(sub(pole, dir.map((v) => v * dot(pole, dir)))), touch = false;
  if (floor) {
    const other = cross(dir, side), u = dot(floor.up, side), v = dot(floor.up, other), need = (floor.min - dot(floor.up, centre)) / (r || 1);
    if (u < need) {
      const top = Math.atan2(v, u), q = need / (Math.hypot(u, v) || 1);
      const open = q >= 1 ? 0 : Math.acos(q);                       // q >= 1: as high as it gets
      const turn = [top - open, top + open].map((t) => Math.atan2(Math.sin(t), Math.cos(t))).sort((x, y) => Math.abs(x) - Math.abs(y))[0];
      side = add(side.map((k) => k * Math.cos(turn)), other, Math.sin(turn));
      touch = true;
    }
  }
  return { joint: add(centre, side, r), end: add(a, dir, d), touch };
}

/** Joints of the body. hang: -1 left .. 1 right; tuck: 0 sitting up to brake .. 1 behind the
 *  screen; lean: of the bike, degrees; ground: height of the asphalt or the kerb under each
 *  knee and elbow over the plane of the tyres ({left: {knee, elbow}, right: {...}}, metres). */
export function riderPose({ hang = 0, tuck = 0, lean = 0, ground = {} }, bike = TEAM_BIKE) {
  const h = clamp(hang, -1, 1), off = Math.abs(h), k = clamp(tuck, 0, 1) * (1 - off);
  const grip = 1 - off;                                             // upright: heels up, knees against the tank
  const toRight = -h, up = upOf(lean);                               // toRight: z of the inside of the corner
  const pelvis = add(bike.seat, [0.075 * (1 - off) + 0.01 * k - 0.02 * off, 0.045 * (1 - off) - 0.01 * k - 0.005 * off, 0.13 * toRight]);
  const rise = ((38 - 27 * k) * (1 - off) + 24 * off) * RAD;         // of the back over the horizontal
  const spine = unit([-Math.cos(rise), Math.sin(rise), 0.22 * toRight]);
  const chest = add(pelvis, spine, BONES.spine);
  const across = unit([0.32 * toRight, 0.2 * h, 1]);                  // the inside shoulder goes lower and further back
  const belly = add(add(pelvis, spine, BONES.spine * 0.48), unit(cross(spine, across)), 0.045 + 0.02 * k);   // arched back
  // The neck goes on from the back, a little up; the helmet looks through the top of the
  // visor, chin down, and in a corner turns to the exit and lies over with the body.
  const nape = rise + (20 - 2 * k - 4 * off) * RAD, neck = unit([-Math.cos(nape), Math.sin(nape), 0.34 * toRight]);
  const out = { pelvis, belly, chest, spine, across, head: add(chest, neck, 0.21), look: { yaw: h * 30, roll: -h * 8, pitch: -14 - 8 * k }, sides: {} };
  for (const [name, s] of [["left", 1], ["right", -1]]) {
    const inside = Math.max(-s * h, 0), outside = Math.max(s * h, 0), floor = (key, gap) => ({ up, min: gap + (ground[name]?.[key] ?? 0) });
    const hip = add(add(pelvis, [0, -0.015, 0]), unit([0, 0.32 * h, 1]), s * HIP_HALF);        // hanging off, the outside hip is higher
    const shoulder = add(chest, across, s * SHOULDER_HALF);
    const ball = [bike.peg[0], bike.peg[1], s * bike.peg[2]];
    const ankle = add(ball, [0.12 - 0.07 * grip, 0.085 + 0.065 * grip + 0.02 * inside, s * (0.02 - 0.02 * grip - 0.03 * inside)]);
    const hand = [bike.hand[0], bike.hand[1], s * bike.hand[2]];
    const knee = bend(hip, ankle, BONES.thigh, BONES.shin, [-1, 0.25 - 0.6 * inside + 0.65 * outside, s * (0.3 - 0.33 * grip + 0.75 * inside - 0.1 * outside)], floor("knee", KNEE_CLEAR));
    const elbow = bend(shoulder, hand, BONES.upperArm, BONES.foreArm, [0.35, -0.8 + 0.8 * outside, s * (0.75 - 0.4 * k + 0.35 * inside + 0.6 * outside)], floor("elbow", ELBOW_CLEAR));
    out.sides[name] = { hip, knee: knee.joint, ankle: knee.end, toe: add(ball, [-0.06, 0.005, 0]), shoulder, elbow: elbow.joint, hand: elbow.end, touch: knee.touch };
  }
  return out;
}

const frame = (p, y, zHint) => { const x = unit(cross(y, zHint)); return { p, x, y: unit(y), z: cross(x, unit(y)) }; };

/** Where each bone of the body mesh goes: origin and axes (y along the bone). */
export function boneFrames(p, bike = TEAM_BIKE, up = [0, 1, 0]) {
  const hips = unit(add([0, 0, 1], p.across, 0.35));
  const f = { pelvis: frame(p.pelvis, sub(p.belly, p.pelvis), hips), belly: frame(p.belly, sub(p.chest, p.pelvis), add(hips, p.across)),
              chest: frame(p.chest, sub(p.chest, p.belly), p.across) };
  const [cy, sy, cr, sr, cp, sp] = [p.look.yaw, p.look.roll, p.look.pitch].flatMap((a) => [Math.cos(-a * RAD), Math.sin(-a * RAD)]);
  const turn = ([x, y, z]) => {                                       // pitch (z), then roll (x), then yaw (y)
    [x, y] = [x * cp - y * sp, x * sp + y * cp];
    [y, z] = [y * cr - z * sr, y * sr + z * cr];
    return [x * cy + z * sy, y, z * cy - x * sy];
  };
  f.head = { p: p.head, x: turn([1, 0, 0]), y: turn([0, 1, 0]), z: turn([0, 0, 1]) };
  const nape = add(p.chest, p.spine, 0.03), skull = add(add(p.head, f.head.y, -0.06), f.head.x, 0.015);     // into the opening of the helmet
  f.neck = frame(nape, sub(skull, nape), p.across);
  for (const [name, s] of [["left", 1], ["right", -1]]) {
    const j = p.sides[name], plane = (a, b, c) => unit(cross(sub(b, a), sub(c, b)));
    const leg = plane(j.hip, j.knee, j.ankle), arm = plane(j.shoulder, j.elbow, j.hand);
    f[`thigh_${name}`] = frame(j.hip, sub(j.knee, j.hip), leg);
    f[`shin_${name}`] = frame(j.knee, sub(j.ankle, j.knee), leg);
    f[`foot_${name}`] = frame(j.ankle, sub(j.toe, j.ankle), [0, 0, 1]);
    f[`arm_${name}`] = frame(j.shoulder, sub(j.elbow, j.shoulder), arm);
    f[`fore_${name}`] = frame(j.elbow, sub(j.hand, j.elbow), arm);
    f[`hand_${name}`] = frame([bike.hand[0], bike.hand[1], s * bike.hand[2]], [-0.75, -0.6, s * 0.15], [0.6, -0.55, s * 0.58]);
    // The slider sits on the outside of the knee; near the asphalt it turns to lie flat on it.
    const out = unit(add(add(f[`thigh_${name}`].x, f[`shin_${name}`].x), [0, 0, s * 1.6])), near = smooth(dot(up, j.knee), KNEE_CLEAR + 0.16, KNEE_CLEAR + 0.02);
    const n = unit(add(out.map((v) => v * (1 - near)), up, -near));
    f[`slider_${name}`] = frame(j.knee, n, sub(j.ankle, j.knee));
  }
  return f;
}

/** Moves of the rider along a ride (same time grid): {rider_hang, rider_tuck}. */
export function riderMoves(ride) {
  const n = ride.t.length;
  if (n < 2) return { rider_hang: ride.t.map(() => 0), rider_tuck: ride.t.map(() => 0) };
  const dt = (ride.t[n - 1] - ride.t[0]) / (n - 1), lead = Math.round(LEAD_S / dt), half = Math.max(Math.round(0.4 / dt), 1);
  const speed = (i) => ride.speed_kmh[clamp(i, 0, n - 1)] ?? 0;
  const hang = [], tuck = [];
  for (let i = 0; i < n; i++) {
    const lean = ride.lean_deg[Math.min(i + lead, n - 1)] ?? 0;
    hang.push(Math.sign(lean) * smooth(Math.abs(lean), 6, FULL_LEAN) * smooth(speed(i), 15, 45));
    const accel = (speed(i + half) - speed(i - half)) / 3.6 / (2 * half * dt);
    tuck.push(smooth(speed(i), 35, 65) * (1 - smooth(-accel, 1.5, 4)) * (1 - 0.8 * smooth(Math.abs(lean), 10, 28)));
  }
  return { rider_hang: blur(hang, HANG_S / dt), rider_tuck: blur(tuck, TUCK_S / dt) };
}

function blur(v, sigma) {
  const r = Math.ceil(2.5 * sigma), w = Array.from({ length: 2 * r + 1 }, (_, i) => Math.exp(-0.5 * ((i - r) / sigma) ** 2));
  const total = w.reduce((a, b) => a + b, 0);
  return v.map((_, i) => w.reduce((sum, k, j) => sum + k * v[clamp(i + j - r, 0, v.length - 1)], 0) / total);
}
