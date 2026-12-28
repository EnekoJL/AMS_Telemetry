// 3D scene of the animation: the bike, the track under it and the camera.
// three.js is heavy (0.7 MB), so anim.js loads this file only when it opens.
//
// Axes: x = east, y = up, z = south, metres. The model (moto.glb) comes with
// its nose to -x, z = 0 in its middle plane and the wheels as separate nodes
// "wheel_front" / "wheel_rear" with their origin on the axle.
import * as THREE from "../vendor/three/three.module.min.js";
import { GLTFLoader } from "../vendor/three/GLTFLoader.js";
import { rampColor } from "./format.js";
import { cssVar } from "./theme.js";

const RAD = Math.PI / 180;
const TRACK_W = 9;             // drawn width, m: the real one is not recorded
const WHEEL_R = 0.3;
const MAX_STEP_M = 8;          // farther than this between two 20 Hz points = GPS outage

/** Cameras: angle from the tail (0 = behind, 90 = right side), height angle, distance. */
export const CAMERAS = {
  tras: { az: 14, el: 14, dist: 4.2, label: "Detrás" },
  lado: { az: 90, el: 6, dist: 3.6, label: "Lado" },
  frente: { az: 180, el: 9, dist: 3.8, label: "Frente" },
  cenital: { az: 0, el: 62, dist: 38, label: "Arriba" },
};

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
    this.shadowPlane.position.y = 0.03;
    this.yaw = new THREE.Group();        // where it points
    this.roll = new THREE.Group();       // lean, about the line between the two contact patches
    this.yaw.add(this.roll);
    this.scene.add(this.ground, this.shadowPlane, this.yaw);
    this.wheels = [];
    this.cam = { ...CAMERAS.tras };
    this.camHeading = null;
    this.applyTheme();
    this.setBike(simpleBike());
  }

  /** The team's model; without it the simple one stays. */
  async loadModel(url) {
    const gltf = await new GLTFLoader().loadAsync(url);
    this.setBike(gltf.scene);
  }

  setBike(model) {
    this.roll.clear();
    const box = new THREE.Box3().setFromObject(model);
    model.position.y -= box.min.y;                          // tyres on the ground
    const aniso = this.renderer.capabilities.getMaxAnisotropy();
    model.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = true;
      for (const m of [o.material].flat()) {
        m.side = THREE.DoubleSide;
        m.metalness = Math.min(m.metalness ?? 0, 0.35);      // no environment map: metal would be black
        if (m.map) m.map.anisotropy = aniso;
      }
    });
    this.wheels = ["wheel_front", "wheel_rear"].map((n) => model.getObjectByName(n)).filter(Boolean);
    this.roll.add(model);
  }

  applyTheme() {
    const dark = document.documentElement.dataset.theme !== "light";
    this.colors = { sky: dark ? "#1c2320" : "#dfe8e2", grass: dark ? "#1f2a23" : "#cfdccf",
                    road: dark ? "#3a413d" : "#8d9690", edge: dark ? "#cfd8d2" : "#ffffff" };
    this.scene.background = new THREE.Color(this.colors.sky);
    this.scene.fog = new THREE.Fog(this.colors.sky, 90, 420);
    this.renderer.toneMappingExposure = dark ? 0.95 : 1.05;
    if (this.track) this.setTrack(...this.track);
  }

  /** Road under the whole ride, the played part [t0, t1] as a line coloured by
   *  speed (same colours as the map) and the finish line. gate: {x, y, heading_deg} | null */
  setTrack(ride, w, gate) {
    this.track = [ride, w, gate];
    this.ground.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
    this.ground.clear();
    const xs = ride.x.filter((v) => v !== null), ys = ride.y.filter((v) => v !== null);
    if (!xs.length) return;
    const [x0, x1] = range(xs), [y0, y1] = range(ys);
    const size = Math.max(x1 - x0, y1 - y0) + 900;
    const grass = new THREE.Mesh(new THREE.PlaneGeometry(size, size).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: this.colors.grass, toneMapped: false }));
    grass.position.set((x0 + x1) / 2, -0.06, -(y0 + y1) / 2);
    this.ground.add(grass);

    const all = ride.t.map((_, i) => i).filter((i) => ride.heading_deg[i] !== null);
    this.ground.add(this.ribbon(ride, all, TRACK_W + 0.5, -0.03, () => this.colors.edge));
    this.ground.add(this.ribbon(ride, all, TRACK_W, 0, () => this.colors.road));
    const [lo, hi] = range(ride.speed_kmh.filter((v) => v !== null).concat(0));
    const now = all.filter((i) => ride.t[i] >= w.t0 && ride.t[i] <= w.t1);
    this.ground.add(this.ribbon(ride, now, 0.22, 0.02, (i) => rampColor(((ride.speed_kmh[i] ?? lo) - lo) / (hi - lo || 1))));
    if (gate) this.ground.add(finishLine(gate));
  }

  ribbon(ride, idx, width, y, color) {
    const pos = [], col = [], tri = [];
    const c = new THREE.Color();
    idx.forEach((i, n) => {
      const h = ride.heading_deg[i] * RAD, hx = (Math.cos(h) * width) / 2, hz = (Math.sin(h) * width) / 2;     // to its right
      pos.push(ride.x[i] - hx, y, -ride.y[i] - hz, ride.x[i] + hx, y, -ride.y[i] + hz);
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
   *  picture (the camera turns after the bike), 0 = jump there. */
  draw(s, dt) {
    if (s && s.x !== null && s.y !== null) {
      this.yaw.position.set(s.x, 0.02, -s.y);
      this.yaw.rotation.y = Math.atan2(-Math.cos(s.heading_deg * RAD), -Math.sin(s.heading_deg * RAD));
      this.roll.rotation.x = -(s.lean_deg ?? 0) * RAD;       // + = right
      for (const w of this.wheels) w.rotation.z = ((s.dist_m ?? 0) / WHEEL_R) % (2 * Math.PI);
      this.shadowPlane.position.set(s.x, 0.03, -s.y);
      this.sun.target.position.copy(this.yaw.position);
      this.sun.position.copy(this.yaw.position).add(new THREE.Vector3(2, 7, 2.5));
      if (this.camHeading === null || !dt) this.camHeading = s.heading_deg;
      const diff = ((s.heading_deg - this.camHeading + 540) % 360) - 180;
      this.camHeading += diff * (1 - Math.exp(-dt * 5));
    }
    const { az, el, dist } = this.cam;
    const a = ((this.camHeading ?? 0) + 180 - az) * RAD, flat = dist * Math.cos(el * RAD);
    const look = this.yaw.position;
    this.camera.position.set(look.x + Math.sin(a) * flat, 0.55 + dist * Math.sin(el * RAD), look.z - Math.cos(a) * flat);
    this.camera.lookAt(look.x, 0.55, look.z);
    this.renderer.render(this.scene, this.camera);
  }
}

const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const range = (a) => a.reduce(([lo, hi], v) => [Math.min(lo, v), Math.max(hi, v)], [Infinity, -Infinity]);

/** Chequered line across the road. */
function finishLine(gate) {
  const g = new THREE.Group();
  const side = TRACK_W / 18;
  for (let row = 0; row < 2; row++) for (let k = 0; k < 18; k++) {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(side, side).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({ color: (row + k) % 2 ? "#ffffff" : "#101010" }));
    m.position.set((k - 8.5) * side, 0, (row - 0.5) * side);
    g.add(m);
  }
  g.position.set(gate.x, 0.012, -gate.y);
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
