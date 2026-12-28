// 3D scene of the animation: the bike, the track under it and the camera.
// three.js is heavy (0.7 MB), so anim.js loads this file only when it opens.
//
// Axes: x = east, y = up, z = south, metres. The model (moto.glb) comes with
// its nose to -x, z = 0 in its middle plane and the wheels as separate nodes
// "wheel_front" / "wheel_rear" with their origin on the axle.
import * as THREE from "../vendor/three/three.module.min.js";
import { GLTFLoader } from "../vendor/three/GLTFLoader.js";
import { rampColor } from "./format.js";
import { follow } from "./ride.js";
import { Rider } from "./rider.js";
import { SIMPLE_BIKE, TEAM_BIKE } from "./rider_pose.js";
import { cssVar } from "./theme.js";

const RAD = Math.PI / 180;
const TRACK_W = 9;             // drawn width at a place that is no known circuit, m
const KERB_W = 1.1, KERB_H = 0.05, VERGE_W = 2.4;
const WHEEL_R = 0.3;
const GLASS = 0.86;            // opacity of the windscreen
const MAX_STEP_M = 8;          // farther than this between two 20 Hz points = GPS outage

/** Cameras: angle from the tail (0 = behind, 90 = right side), height angle, distance. */
export const CAMERAS = {
  tras: { az: 14, el: 14, dist: 4.2, label: "Detrás" },
  lado: { az: 90, el: 6, dist: 3.6, label: "Lado" },
  frente: { az: 180, el: 9, dist: 3.8, label: "Frente" },
  cenital: { az: 0, el: 62, dist: 38, label: "Arriba" },
};

/** A bike on the road: where it points, the hill, the lean, its wheels and its rider. */
class Rig {
  constructor() {
    this.yaw = new THREE.Group();        // where it points
    this.pitch = new THREE.Group();      // up or down the hill
    this.roll = new THREE.Group();       // lean, about the line between the two contact patches
    this.pitch.add(this.roll);
    this.yaw.add(this.pitch);
    this.wheels = [];
    this.rider = new Rider();
  }

  setModel(model, contacts) {
    this.roll.clear();
    this.wheels = ["wheel_front", "wheel_rear"].map((n) => model.getObjectByName(n)).filter(Boolean);
    this.rider.bike = contacts;
    this.roll.add(model, this.rider.group);
  }

  /** up = height of the road under it. groundUnder(p) = height of the ground under one of its points. */
  place(s, up, groundUnder) {
    this.yaw.position.set(s.x, 0.02 + up, -s.y);
    this.pitch.rotation.z = -Math.atan((s.slope_pct ?? 0) / 100);      // nose (-x) up on a climb
    this.yaw.rotation.y = Math.atan2(-Math.cos(s.heading_deg * RAD), -Math.sin(s.heading_deg * RAD));
    this.roll.rotation.x = -(s.lean_deg ?? 0) * RAD;       // + = right
    if (this.rider.group.visible) this.rider.pose(s, groundUnder);
    for (const w of this.wheels) w.rotation.z = ((s.dist_m ?? 0) / WHEEL_R) % (2 * Math.PI);
  }
}

export class BikeScene {
  constructor(canvas) {
    this.canvas = canvas;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.shadowMap.enabled = true;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(42, 1, 0.1, 1500);
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8a9088, 2.2));
    this.sun = new THREE.DirectionalLight(0xffffff, 2.6);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(1024, 1024);
    Object.assign(this.sun.shadow.camera, { left: -2, right: 2, top: 2, bottom: -2, near: 1, far: 14 });
    this.sun.shadow.bias = -0.0015;
    this.scene.add(this.sun, this.sun.target);

    this.ground = new THREE.Group();
    this.shadowPlane = new THREE.Mesh(new THREE.PlaneGeometry(6, 6).rotateX(-Math.PI / 2), new THREE.ShadowMaterial({ opacity: 0.45 }));
    this.shadowPlane.receiveShadow = true;
    this.shadowPlane.position.y = 0.02;
    this.bike = new Rig();
    this.bike.pitch.add(this.shadowPlane);
    this.ghost = null;                   // made the first time one is asked for
    this.scene.add(this.ground, this.bike.yaw);
    this.cam = { ...CAMERAS.tras };
    this.camHeading = null;
    this.applyTheme();
    this.setBike(simpleBike(), SIMPLE_BIKE);
  }

  /** The team's model; without it the simple one stays. */
  async loadModel(url) {
    const gltf = await new GLTFLoader().loadAsync(url);
    this.setBike(gltf.scene);
  }

  setBike(model, contacts = TEAM_BIKE) {
    const box = new THREE.Box3().setFromObject(model);
    model.position.y -= box.min.y;                          // tyres on the ground
    const aniso = this.renderer.capabilities.getMaxAnisotropy();
    model.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = true;
      for (const m of [o.material].flat()) {
        m.side = THREE.DoubleSide;
        if (m.transmission) {                                // see-through glass would draw the whole scene twice
          m.transmission = 0;
          Object.assign(m, { transparent: true, opacity: GLASS, depthWrite: false, forceSinglePass: true });
        }
        m.metalness = Math.min(m.metalness ?? 0, 0.35);      // no environment map: metal would be black
        if (m.map) m.map.anisotropy = aniso;
      }
    });
    const old = this.model?.[0];
    this.bike.setModel(model, contacts);
    this.model = [model, contacts];
    if (this.ghost) this.dressGhost();                      // its shapes are the ones of the model
    old?.traverse((o) => { o.geometry?.dispose(); [o.material].flat().forEach((m) => m?.dispose()); });
  }

  get rider() { return this.bike.rider; }

  showRider(on) { for (const b of [this.bike, this.ghost]) if (b) b.rider.group.visible = on; }

  /** The ghost bike: same shapes in one see-through colour. Half of the samples of every
   *  pixel are left out (alpha to coverage), so one pass is enough and nothing inside shows. */
  async addGhost() {
    if (!this.ghost) this.buildGhost();
    this.ghostRider ??= this.ghost.rider.load(this.renderer, null, this.ghostPaint)
      .catch((err) => { this.ghostRider = null; throw err; });               // the next time it is tried again
    await this.ghostRider;
  }

  buildGhost() {
    this.ghostPaint = new THREE.MeshLambertMaterial({ color: cssVar("--ghost"), emissive: cssVar("--ghost"), emissiveIntensity: 0.35, opacity: 0.5, alphaToCoverage: true, side: THREE.DoubleSide });
    this.ghost = new Rig();
    this.ghost.yaw.visible = false;
    this.ghost.rider.group.visible = this.rider.group.visible;
    this.scene.add(this.ghost.yaw);
    this.dressGhost();
  }

  dressGhost() {
    const copy = this.model[0].clone(true);              // shares the shapes, not the paint
    copy.traverse((o) => { if (o.isMesh) { o.material = this.ghostPaint; o.castShadow = false; } });
    this.ghost.setModel(copy, this.model[1]);
  }

  applyTheme() {
    const dark = document.documentElement.dataset.theme !== "light";
    this.colors = { sky: dark ? "#1c2320" : "#dfe8e2", grass: dark ? "#1f2a23" : "#cfdccf",
                    road: dark ? "#3a3f41" : "#8d9690", edge: dark ? "#cfd8d2" : "#ffffff" };
    this.scene.background = new THREE.Color(this.colors.sky);
    this.renderer.toneMappingExposure = dark ? 0.95 : 1.05;
    for (const c of ["color", "emissive"]) this.ghostPaint?.[c].set(cssVar("--ghost"));
    if (this.track) this.setTrack(...this.track);
  }

  /** The known circuit (or, without one, a road under the whole ride), the played part [t0, t1] as a line coloured by
   *  speed (same colours as the map) and the finish line. gate: {x, y, heading_deg} | null.
   *  circuit: file of circuits.py; ride.circuit = where its frame is. */
  setTrack(ride, w, gate, circuit) {
    this.track = [ride, w, gate, circuit];
    this.base = circuit ? Math.min(...circuit.z) : 0;       // heights from the lowest point of the road
    this.scene.fog = circuit ? new THREE.Fog(this.colors.sky, 220, 1100) : new THREE.Fog(this.colors.sky, 90, 420);
    this.ground.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
    this.ground.clear();
    this.ghostLine = null;                                  // cleared with the rest
    const xs = ride.x.filter((v) => v !== null), ys = ride.y.filter((v) => v !== null);
    if (!xs.length) return;
    const [x0, x1] = range(xs), [y0, y1] = range(ys);
    const size = Math.max(x1 - x0, y1 - y0) + 900;
    const all = ride.t.map((_, i) => i).filter((i) => ride.heading_deg[i] !== null);
    if (circuit) this.ground.add(...circuitMeshes(circuit, ride.circuit, this.base, this.colors));
    else {
    const grass = new THREE.Mesh(new THREE.PlaneGeometry(size, size).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: this.colors.grass, toneMapped: false }));
    grass.position.set((x0 + x1) / 2, -0.06, -(y0 + y1) / 2);
    this.ground.add(grass);
    this.ground.add(this.ribbon(ride, all, TRACK_W + 0.5, -0.03, () => this.colors.edge));
    this.ground.add(this.ribbon(ride, all, TRACK_W, 0, () => this.colors.road));
    }
    const [lo, hi] = range(ride.speed_kmh.filter((v) => v !== null).concat(0));
    const now = all.filter((i) => ride.t[i] >= w.t0 && ride.t[i] <= w.t1);
    this.ground.add(this.ribbon(ride, now, 0.22, 0.024, (i) => rampColor(((ride.speed_kmh[i] ?? lo) - lo) / (hi - lo || 1))));
    if (gate) {
      const at = circuit ? nearestStation(circuit, gate.x - ride.circuit.dx, gate.y - ride.circuit.dy) : null;
      this.ground.add(finishLine(at ? { ...gate, ...at, x: at.x + ride.circuit.dx, y: at.y + ride.circuit.dy, z: at.z - this.base } : gate));
    }
    if (this.ghostLap) this.setGhostLine(...this.ghostLap);
  }

  /** Line of the ghost's lap on the road, see-through in its colour. No ride = none. */
  setGhostLine(ride, lap) {
    this.ghostLap = ride ? [ride, lap] : null;
    if (this.ghostLine) {
      this.ground.remove(this.ghostLine);
      this.ghostLine.geometry.dispose();
      this.ghostLine.material.dispose();
      this.ghostLine = null;
    }
    if (!ride) return;
    const idx = ride.t.map((_, i) => i).filter((i) => ride.t[i] >= lap.t0 && ride.t[i] <= lap.t1 && ride.heading_deg[i] !== null);
    const color = cssVar("--ghost");
    this.ghostLine = this.ribbon(ride, idx, 0.22, 0.03, () => color);
    Object.assign(this.ghostLine.material, { transparent: true, opacity: 0.5, depthWrite: false });
    this.ghostLine.renderOrder = -1;                        // before the shadow of the bike, which would hide it
    this.ground.add(this.ghostLine);
  }

  /** Height of the asphalt or the kerb under a point of the bike, over the plane of its tyres. */
  groundUnder(p, bike) {
    const [ride, , , c] = this.track ?? [];
    if (!c) return 0;
    bike.yaw.updateMatrixWorld();
    const local = new THREE.Vector3(...p).applyMatrix4(bike.roll.matrix), world = local.clone().applyMatrix4(bike.pitch.matrixWorld);
    // never under the plane of the tyres: the speed line is painted there
    return Math.max(roadHeight(c, world.x - ride.circuit.dx, -world.z - ride.circuit.dy) - this.base - (world.y - local.y), 0);
  }

  height(z) { return z === null || z === undefined ? 0 : z - this.base; }

  ribbon(ride, idx, width, y, color) {
    const pos = [], col = [], tri = [];
    const c = new THREE.Color();
    idx.forEach((i, n) => {
      const h = ride.heading_deg[i] * RAD, hx = (Math.cos(h) * width) / 2, hz = (Math.sin(h) * width) / 2;     // to its right
      const up = y + this.height(ride.z?.[i]);
      pos.push(ride.x[i] - hx, up, -ride.y[i] - hz, ride.x[i] + hx, up, -ride.y[i] + hz);
      c.set(color(i));
      col.push(c.r, c.g, c.b, c.r, c.g, c.b);
      const p = idx[n - 1];
      if (n && i === p + 1 && Math.hypot(ride.x[i] - ride.x[p], ride.y[i] - ride.y[p]) < MAX_STEP_M) {
        const a = 2 * n;
        tri.push(a - 2, a - 1, a, a - 1, a + 1, a);
      }
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
    g.setIndex(tri);
    return new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, toneMapped: false }));
  }

  setCamera(name) { Object.assign(this.cam, CAMERAS[name]); }

  orbit(dx, dy) {
    this.cam.az -= dx * 0.4;
    this.cam.el = clamp(this.cam.el + dy * 0.3, 2, 88);
  }

  zoom(k) { this.cam.dist = clamp(this.cam.dist * k, 1.8, 140); }

  resize(width, height) {
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  }

  /** Draw the bike as sample s says (ride.js). dt = seconds since the last
   *  picture (the camera turns after the bike), 0 = jump there. ghost: sample of the other lap, or null. */
  draw(s, dt, ghost = null) {
    const put = (bike, at) => bike.place(at, this.height(at.z), (p) => this.groundUnder(p, bike));
    if (this.ghostLine) this.ghostLine.visible = Boolean(ghost);
    if (this.ghost) {
      this.ghost.yaw.visible = Boolean(ghost) && ghost.x !== null && ghost.y !== null;
      if (this.ghost.yaw.visible) put(this.ghost, ghost);
    }
    if (s && s.x !== null && s.y !== null) {
      put(this.bike, s);
      this.sun.target.position.copy(this.bike.yaw.position);
      this.sun.position.copy(this.bike.yaw.position).add(new THREE.Vector3(2, 7, 2.5));
      this.camHeading = follow(this.camHeading, s.heading_deg, dt);
    }
    const { az, el, dist } = this.cam;
    const a = ((this.camHeading ?? 0) + 180 - az) * RAD, flat = dist * Math.cos(el * RAD);
    const look = this.bike.yaw.position;
    this.camera.position.set(look.x + Math.sin(a) * flat, look.y + 0.55 + dist * Math.sin(el * RAD), look.z - Math.cos(a) * flat);
    this.camera.lookAt(look.x, look.y + 0.55, look.z);
    this.renderer.render(this.scene, this.camera);
  }
}

const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const range = (a) => a.reduce(([lo, hi], v) => [Math.min(lo, v), Math.max(hi, v)], [Infinity, -Infinity]);

/** Terrain, painted verge, asphalt, white edge lines and kerbs of a known circuit. */
function circuitMeshes(c, off, base, colors) {
  const n = c.x.length, L = [], R = [];
  for (let i = 0; i < n; i++) {
    const a = (i + n - 1) % n, b = (i + 1) % n, d = Math.hypot(c.x[b] - c.x[a], c.y[b] - c.y[a]);
    const nx = -(c.y[b] - c.y[a]) / d, ny = (c.x[b] - c.x[a]) / d;        // to its left
    L.push([nx, ny, c.left_m[i]]);
    R.push([-nx, -ny, c.right_m[i]]);
  }
  // point at `out` metres beyond the edge of a side, `up` metres over the road
  const at = (side, i, out, up) => [c.x[i] + off.dx + side[i][0] * (side[i][2] + out), c.z[i] - base + up, -(c.y[i] + off.dy + side[i][1] * (side[i][2] + out))];
  const mid = (p, q, k) => p.map((v, j) => v + (q[j] - v) * k);
  const strips = { flat: new Quads(), top: new Quads() };
  const stripes = c.kerb_colors.map((h) => new THREE.Color(h)), green = [new THREE.Color("#e9efe9"), new THREE.Color("#2c9a63")];
  const road = new THREE.Color(colors.road), white = new THREE.Color("#eef1ee"), verge = c.verge && new THREE.Color(c.verge);
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    const tone = road.clone().multiplyScalar(0.955 + 0.09 * ((i * 7919) % 13) / 13);      // uneven asphalt: the speed can be seen
    strips.flat.add(at(L, i, 0, 0), at(R, i, 0, 0), at(L, j, 0, 0), at(R, j, 0, 0), tone);
    for (const [side, kerb] of [[L, c.kerb_left], [R, c.kerb_right]]) {
      strips.top.add(at(side, i, -0.22, 0.012), at(side, i, -0.08, 0.012), at(side, j, -0.22, 0.012), at(side, j, -0.08, 0.012), white);
      if (verge) strips.flat.add(at(side, i, 0, -0.01), at(side, i, VERGE_W, -0.03), at(side, j, 0, -0.01), at(side, j, VERGE_W, -0.03), verge);
      if (!kerb[i] || !kerb[j]) continue;
      const a0 = at(side, i, 0, 0.008), a1 = at(side, i, KERB_W, KERB_H), b0 = at(side, j, 0, 0.008), b1 = at(side, j, KERB_W, KERB_H);
      const pair = kerb[i] === 2 ? green : stripes;
      strips.top.add(a0, a1, mid(a0, b0, 0.5), mid(a1, b1, 0.5), pair[0]);
      strips.top.add(mid(a0, b0, 0.5), mid(a1, b1, 0.5), b0, b1, pair[1]);
    }
  }
  return [terrain(c.terrain, off, base, colors.grass), strips.flat.mesh(), strips.top.mesh()];
}

class Quads {
  constructor() { this.pos = []; this.col = []; }
  add(a, b, c, d, color) {
    this.pos.push(...a, ...b, ...c, ...b, ...d, ...c);
    for (let k = 0; k < 6; k++) this.col.push(color.r, color.g, color.b);
  }
  mesh() {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3));
    g.setAttribute("color", new THREE.Float32BufferAttribute(this.col, 3));
    return new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, toneMapped: false }));
  }
}

/** Ground from the height grid, shaded by its slope so that the hills are seen. */
function terrain(t, off, base, color) {
  const ny = t.z_dm.length / t.nx, pos = [], col = [], tri = [], c = new THREE.Color(color);
  const h = (i, j) => t.z_dm[clamp(j, 0, ny - 1) * t.nx + clamp(i, 0, t.nx - 1)] / 10;
  for (let j = 0; j < ny; j++) for (let i = 0; i < t.nx; i++) {
    pos.push(t.x0 + i * t.cell_m + off.dx, h(i, j) - base, -(t.y0 + j * t.cell_m + off.dy));
    const gx = (h(i + 1, j) - h(i - 1, j)) / (2 * t.cell_m), gy = (h(i, j + 1) - h(i, j - 1)) / (2 * t.cell_m);
    const s = clamp(1 + 1.6 * (gx - gy), 0.6, 1.5) * (0.97 + 0.06 * (((i * 31 + j * 17) % 7) / 7));
    col.push(c.r * s, c.g * s, c.b * s);
    if (i && j) { const a = j * t.nx + i; tri.push(a, a - 1, a - t.nx, a - 1, a - t.nx - 1, a - t.nx); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(tri);
  return new THREE.Mesh(g, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, toneMapped: false }));
}

/** Centre, width and height of the road next to a point: the finish line goes from edge to edge. */
function nearestStation(c, x, y) {
  let i = 0, best = Infinity;
  c.x.forEach((v, k) => { const d = (v - x) ** 2 + (c.y[k] - y) ** 2; if (d < best) { best = d; i = k; } });
  const j = (i + 1) % c.x.length;
  return { i, x: c.x[i], y: c.y[i], z: c.z[i], width: c.left_m[i] + c.right_m[i], heading_deg: Math.atan2(c.x[j] - c.x[i], c.y[j] - c.y[i]) / RAD };
}

/** Height of the drawn road, kerb or verge at a point. Before and after a kerb it ramps up, so nothing jumps. */
function roadHeight(c, x, y) {
  const n = c.x.length, near = nearestStation(c, x, y).i;
  // metres past the cross line of a station: the road is drawn between those lines
  const past = (q) => {
    const a = (q + n - 1) % n, b = (q + 1) % n, dx = c.x[b] - c.x[a], dy = c.y[b] - c.y[a];
    return ((x - c.x[q]) * dx + (y - c.y[q]) * dy) / Math.hypot(dx, dy);
  };
  const i = past(near) >= 0 ? near : (near + n - 1) % n, p0 = past(i), p1 = past((i + 1) % n), k = clamp(p0 / (p0 - p1 || 1), 0, 1);
  const j = (i + 1) % n, mix = (v) => v[i] + (v[j] - v[i]) * k;
  const dx = c.x[j] - c.x[i], dy = c.y[j] - c.y[i], left = (dx * (y - c.y[i]) - dy * (x - c.x[i])) / Math.hypot(dx, dy);
  const kerb = left > 0 ? c.kerb_left : c.kerb_right, out = Math.abs(left) - mix(left > 0 ? c.left_m : c.right_m);
  const on = (q) => (kerb[(q + n) % n] ? 1 : 0), whole = on(i) && on(j);
  const rise = whole ? 1 : Math.max(on(i) && on(i - 1) ? 1 - k : 0, on(j) && on(j + 1) ? k : 0);
  const across = out < KERB_W + 0.08 ? clamp(out / KERB_W, 0, 1) : clamp((KERB_W + 0.3 - out) / 0.22, 0, 1);      // falls softly beyond it
  return mix(c.z) + KERB_H * rise * across;
}

/** Chequered line across the road. */
function finishLine(gate) {
  const g = new THREE.Group();
  const side = (gate.width ?? TRACK_W) / 18;
  for (let row = 0; row < 2; row++) for (let k = 0; k < 18; k++) {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(side, side).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: (row + k) % 2 ? "#ffffff" : "#101010" }));
    m.position.set((k - 8.5) * side, 0, (row - 0.5) * side);
    g.add(m);
  }
  g.position.set(gate.x, 0.02 + (gate.z ?? 0), -gate.y);
  g.rotation.y = -gate.heading_deg * RAD;
  return g;
}

/** Stand-in while there is no moto.glb: enough to see the lean. */
function simpleBike() {
  const g = new THREE.Group();
  const mat = (color) => new THREE.MeshStandardMaterial({ color, roughness: 0.6 });
  for (const [name, x] of [["wheel_front", -0.68], ["wheel_rear", 0.68]]) {
    const w = new THREE.Group();
    w.name = name;
    w.position.set(x, WHEEL_R, 0);
    w.add(new THREE.Mesh(new THREE.TorusGeometry(0.245, 0.055, 12, 36), mat("#15181a")));
    for (let k = 0; k < 3; k++) {
      const spoke = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.03, 0.03), mat("#9aa39d"));
      spoke.rotation.z = (k * Math.PI) / 3;
      w.add(spoke);
    }
    g.add(w);
  }
  const part = (l, h, w, x, y, tilt, color) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(l, h, w), mat(color));
    m.position.set(x, y, 0);
    m.rotation.z = tilt;
    g.add(m);
  };
  const green = cssVar("--brand");
  part(0.95, 0.4, 0.26, -0.02, 0.55, 0, green);
  part(0.6, 0.16, 0.22, 0.05, 0.84, 0.05, "#20262a");
  part(0.5, 0.1, 0.18, 0.6, 0.86, 0.25, green);
  part(0.62, 0.05, 0.16, -0.56, 0.62, -1.15, "#9aa39d");
  part(0.05, 0.04, 0.6, -0.42, 0.95, 0, "#20262a");
  return g;
}
