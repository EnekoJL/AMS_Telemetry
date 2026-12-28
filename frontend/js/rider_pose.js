// Posture of the dummy rider (no DOM, no three.js: checked by tests/js/rider_pose.test.mjs).
// The rider is NOT recorded: this is what a rider would roughly do with the lean, the
// speed and the acceleration of the ride. Hands and feet never leave the bike.
//
// Bike axes, metres: x to the tail, y up from the ground, z to the rider's left.

/** Where the body touches the bike; sides are mirrored in z. */
export const TEAM_BIKE = { seat: [0.52, 0.815, 0], hand: [-0.105, 0.85, 0.265], peg: [0.545, 0.40, 0.225] };
export const SIMPLE_BIKE = { seat: [0.2, 1.0, 0], hand: [-0.42, 0.97, 0.25], peg: [0.3, 0.42, 0.2] };

export const BONES = { thigh: 0.42, shin: 0.41, upperArm: 0.29, foreArm: 0.27, spine: 0.47, neck: 0.21 };
const HIP_HALF = 0.095, SHOULDER_HALF = 0.185;
const FULL_LEAN = 38;                 // from here the rider hangs off all the way
const LEAD_S = 0.3;                   // moves this much before the bike leans
const HANG_S = 0.35, TUCK_S = 0.3;    // and takes this long (sigma)

const add = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const sub = (a, b) => add(a, b, -1);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const len = (a) => Math.hypot(...a);
const unit = (a) => { const l = len(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const smooth = (v, a, b) => { const k = clamp((v - a) / (b - a), 0, 1); return k * k * (3 - 2 * k); };

/** Knee or elbow between a and b (bones la, lb) on the side of `pole`. If b is out of
 *  reach the limb is straight and `end` is as near as it gets. */
export function bend(a, b, la, lb, pole) {
  const ab = sub(b, a), dir = unit(ab), d = clamp(len(ab), Math.abs(la - lb) + 1e-3, la + lb - 1e-3);
  const along = (la * la - lb * lb + d * d) / (2 * d);
  const side = unit(sub(pole, dir.map((v) => v * dot(pole, dir))));
  return { joint: add(add(a, dir, along), side, Math.sqrt(Math.max(la * la - along * along, 0))), end: add(a, dir, d) };
}

/** Joints of the body. hang: -1 left .. 1 right; tuck: 0 sitting up .. 1 behind the screen. */
export function riderPose({ hang = 0, tuck = 0 }, bike = TEAM_BIKE) {
  const h = clamp(hang, -1, 1), off = Math.abs(h), k = clamp(tuck, 0, 1);
  const toRight = -h;                                                // z of the inside of the corner
  const pelvis = add(bike.seat, [0.11 * k * (1 - off) - 0.03 * off, -0.035 * off, 0.15 * toRight]);
  const rise = ((52 - 32 * k) * (1 - off) + 36 * off) * (Math.PI / 180);         // of the back over the horizontal
  const aside = 0.16 * toRight;                                      // the back also points to the inside
  const spine = unit([-Math.cos(rise), Math.sin(rise), aside]);
  const chest = add(pelvis, spine, BONES.spine);
  const across = unit([0.32 * toRight, 0.22 * h, 1]);                // the inside shoulder goes lower and further back
  const neck = unit([-0.62 - 0.3 * k, 0.78 - 0.42 * k * (1 - off) - 0.2 * off, 0.3 * toRight]);
  const out = { pelvis, chest, spine, across, head: add(chest, neck, BONES.neck), look: { yaw: h * 22, roll: -h * 24 }, sides: {} };
  for (const [name, s] of [["left", 1], ["right", -1]]) {
    const inside = Math.max(-s * h, 0), outside = Math.max(s * h, 0);
    const hip = add(pelvis, [0, -0.02, s * HIP_HALF]);
    const shoulder = add(chest, across, s * SHOULDER_HALF);
    const ball = [bike.peg[0], bike.peg[1], s * bike.peg[2]];
    const ankle = add(ball, [0.12, 0.075 + 0.02 * inside, s * (0.02 - 0.03 * inside)]);
    const hand = [bike.hand[0], bike.hand[1], s * bike.hand[2]];
    const knee = bend(hip, ankle, BONES.thigh, BONES.shin, [-1, 0.25 - 0.55 * inside, s * (0.42 + 1.5 * inside - 0.2 * outside)]);
    const elbow = bend(shoulder, hand, BONES.upperArm, BONES.foreArm, [0.35, -0.75, s * (0.75 + 0.5 * inside)]);
    out.sides[name] = { hip, knee: knee.joint, ankle: knee.end, toe: add(ball, [-0.045, -0.005, 0]), shoulder, elbow: elbow.joint, hand: elbow.end };
  }
  return out;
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
    tuck.push(smooth(speed(i), 60, 115) * (1 - smooth(-accel, 0.8, 3)) * (1 - 0.7 * smooth(Math.abs(lean), 10, 30)));
  }
  return { rider_hang: blur(hang, HANG_S / dt), rider_tuck: blur(tuck, TUCK_S / dt) };
}

function blur(v, sigma) {
  const r = Math.ceil(2.5 * sigma), w = Array.from({ length: 2 * r + 1 }, (_, i) => Math.exp(-0.5 * ((i - r) / sigma) ** 2));
  const total = w.reduce((a, b) => a + b, 0);
  return v.map((_, i) => w.reduce((sum, k, j) => sum + k * v[clamp(i + j - r, 0, v.length - 1)], 0) / total);
}
