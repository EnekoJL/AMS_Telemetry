// The animation around its scene: loading, playing, ghosts (frontend/js/anim.js). The scene is a fake one.
import assert from "node:assert/strict";
import { element, pending, picture, settle } from "./lib/page.mjs";
console.warn = () => {};              // the scene that fails on purpose
process.removeAllListeners("warning"); // many animations in one page
const { api } = await import("../../frontend/js/api.js");
const { Animation } = await import("../../frontend/js/anim.js");
const { state } = await import("../../frontend/js/state.js");

const N = 1200, list = (f) => Array.from({ length: N }, (_, i) => f(i));
const ride = (tag, more = {}) => ({ tag, t: list((i) => i / 10), x: list((i) => i), y: list((i) => Math.sin(i / 50)), heading_deg: list(() => 90), lean_deg: list(() => 0),
  speed_kmh: list(() => 50), dist_m: list((i) => i), lat0: 41, lon0: 0, k_lon: 80000, k_lat: 110000, circuit: null, ...more });
const laps = (shift = 0) => ({ gate: { lat: 41 + shift, lon: 0, heading_deg: 0 },
  laps: [1, 2, 3].map((n) => ({ kind: "lap", n, t0: shift + n * 20, t1: shift + n * 20 + 20, time_s: 20, best: n === 2 })) });
const OTHER = [{ id: "2026-01-01_10-00-00", name: "x", laps: [{ n: 1, t0: 10, t1: 30, time_s: 20 }] }], PICK = "2026-01-01_10-00-00|1";

function open(options = {}) {
  const log = { scenes: 0, closed: 0, toasts: [], times: [], tracks: [], lines: [] };
  const el = element();
  el.hidden = true;
  const a = new Animation(el, { onTime: (t) => log.times.push(t), onClose: () => { log.closed++; a.hide(); }, toast: (m) => log.toasts.push(m), ...options });
  a.load3d = async function () {
    log.scenes++;
    this.build();
    await settle();
    this.scene = { setTrack: (r) => log.tracks.push(r.tag), setGhostLine: (r) => log.lines.push(r?.tag ?? null), draw() {}, resize() {}, setCamera() {}, async addGhost() {} };
  };
  state.sessionId = "A";
  state.laps = laps();
  state.selectedLap = null;
  state.cursorT = null;
  localStorage.setItem("ams.anim.ghost", "");
  api.motion = async (id) => ride(id);
  return [a, log];
}
api.circuits = async () => ({ circuits: [] });
api.ghosts = async () => ({ sessions: [] });
api.sessions = async () => ({ sessions: [] });
api.circuit = async () => ({ x: [0], y: [0] });

{ // opened, closed and opened while it loads: one scene
  const [a, log] = open();
  a.show(); a.hide(); a.show();
  await settle(); await settle();
  assert.deepEqual([log.scenes, a.ride.tag, a.playing], [1, "A", true]);
  a.hide();
}
{ // no 3D: said once, and tried again the next time
  const [a, log] = open(), load3d = a.load3d;
  a.load3d = async () => { throw new Error("no WebGL"); };
  await a.show();
  assert.deepEqual([log.closed, log.toasts.length, a.open], [1, 1, false]);
  a.load3d = load3d;
  await a.show();
  assert.equal(a.ride.tag, "A");
  a.hide();
}
{ // the answer of the session before arrives late, well or badly: the new one stays
  for (const end of ["resolve", "reject"]) {
    const [a, log] = open(), slow = pending();
    api.motion = (id) => (id === "A" ? slow.promise : Promise.resolve(ride(id)));
    a.show(); await settle(); await settle();
    state.sessionId = "B";
    a.reset();
    await a.show();
    slow[end](end === "resolve" ? ride("A") : new Error("late"));
    await settle();
    assert.deepEqual([a.open, a.playing, a.ride.tag, log.closed, log.toasts], [true, true, "B", 0, []]);
    a.hide();
  }
}
{ // changing the session while it plays does not move the charts of the new one
  const [a, log] = open();
  await a.show();
  log.times.length = 0;
  a.reset();
  assert.deepEqual(log.times, []);
}
{ // a sample that fails is forgotten
  const [a, log] = open();
  await a.show();
  api.circuitSample = async () => { throw new Error("sin muestra"); };
  await a.setSample("fk1");
  assert.deepEqual([a.open, a.sample, log.toasts], [false, null, ["sin muestra"]]);
  await a.show();
  assert.deepEqual([a.open, a.ride.tag], [true, "A"]);
  a.hide();
}
{ // back from a sample: until the session arrives nothing of the sample is taken for it
  const [a, log] = open(), slow = pending();
  await a.show();
  api.circuitSample = async () => ride("SAMPLE", { sample: true, circuit: { id: "fk1", dx: 0, dy: 0 } });
  await a.setSample("fk1");
  assert.equal(a.ride.tag, "SAMPLE");
  api.motion = () => slow.promise;
  const back = a.setSample("");
  log.times.length = log.tracks.length = 0;
  state.selectedLap = state.laps.laps[1];
  a.setLap(); a.play();
  a.$(".an-pos").listeners.input({ target: { value: "77" } });
  assert.deepEqual([log.tracks, log.times, a.playing], [[], [], false]);
  slow.resolve(ride("A"));
  await back;
  assert.deepEqual([log.tracks, a.playing], [["A"], true]);
  a.hide();
}
{ // the finish line moves while the ghost of another session loads: its lap was timed at the old one
  const [a, log] = open(), slow = pending();
  await a.show();
  a.others = OTHER;
  api.motion = () => slow.promise;
  const pick = a.setGhost(PICK);
  state.laps = laps(0.5);
  a.setLap();
  slow.resolve(ride("X"));
  await pick; await settle();
  assert.deepEqual([a.ghost, log.lines.at(-1)], [null, null]);
  a.hide();
}
{ // a ghost chosen over "best" stays, though a lap is clicked before it is there
  const [a] = open(), slow = pending();
  localStorage.setItem("ams.anim.ghost", "best");
  await a.show(); await settle();
  assert.equal(a.ghost.key, "best");
  a.others = OTHER;
  api.motion = () => slow.promise;
  const pick = a.setGhost(PICK);
  state.selectedLap = state.laps.laps[0];
  a.setLap();
  slow.resolve(ride("X"));
  await pick; await settle();
  assert.equal(a.ghost.key, PICK);
  // and "best" follows the finish line
  await a.setGhost("best");
  state.selectedLap = null;
  state.laps = laps(0.5);
  a.setLap(); await settle();
  assert.deepEqual([a.ghost.key, a.ghost.lap.t0], ["best", 40.5]);
  a.hide();
}
{ // pause and play in the same picture: still one picture at a time
  const [a] = open();
  await a.show();
  picture(1000);
  for (let i = 0; i < 5; i++) { a.pause(); a.play(); }
  assert.equal(picture(1016), 1);
  assert.equal(picture(1032), 1);
  // the end of the session: it stops there, and play starts again
  a.t = 119.85;
  for (let now = 1100, i = 0; i < 30; i++) picture(now += 50);
  assert.deepEqual([a.playing, a.t], [false, a.window.t1]);
  a.play();
  assert.equal(a.t, a.window.t0);
  a.hide();
  assert.equal(picture(5000), 0);
}
{ // behind another view it loads but does not play
  const [a] = open({ visible: () => false });
  await a.show();
  assert.deepEqual([a.ride.tag, a.playing], ["A", false]);
  a.hide();
}
{ // the space bar goes back to play / pause after these buttons
  const [a] = open();
  await a.show();
  const full = element(), cam = element();
  cam.dataset.cam = "tras";
  a.$(".an-full").listeners.click({ currentTarget: full });
  a.$(".an-cams").listeners.click({ target: cam });
  assert.deepEqual([full.blurred, cam.blurred], [1, 1]);
  a.hide();
}
{ // figures of the ghost: at the same place, or the ones of the bike that is drawn
  const [a] = open();
  // lap 2 goes at twice the pace of lap 1 over the same road; speed = the place itself
  const pos = (t) => (t < 40 ? (t - 20) * 50 : t < 50 ? (t - 40) * 100 : 0);
  api.motion = async () => ride("A", { dist_m: list((i) => (i / 10 < 40 ? (i / 10 - 20) * 50 : 1000 + (i / 10 - 40) * 100)), speed_kmh: list((i) => pos(i / 10)) });
  state.laps = { gate: laps().gate, laps: [{ kind: "lap", n: 1, t0: 20, t1: 40, time_s: 20 }, { kind: "lap", n: 2, t0: 40, t1: 50, time_s: 10, best: true }] };
  await a.show();
  a.pause();
  await a.setGhost("|2");
  a.seek(24);                                                      // 200 m; at that time the ghost is at 400 m
  const speed = a.$(".an-speed s"), means = a.$(".an-means");
  assert.deepEqual([a.compare, speed.textContent], ["here", "200"]);
  const said = means.textContent, gap = a.$(".an-ghost").querySelector(".an-gap b").textContent;
  a.$(".an-ghost .seg").listeners.click({ target: { dataset: { compare: "now" }, blur() {} } });
  assert.equal(speed.textContent, "400");
  assert.notEqual(means.textContent, said);
  assert.equal(a.$(".an-ghost").querySelector(".an-gap b").textContent, gap);      // the time gap is always the one of the place
  assert.equal(localStorage.getItem("ams.anim.compare"), "now");
  a.toggleCompare();
  assert.equal(speed.textContent, "200");
  a.hide();
}
console.log("ok");
