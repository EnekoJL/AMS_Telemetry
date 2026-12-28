// The dummy rider of the animation: a jointed doll drawn over rider_pose.js.
import * as THREE from "../vendor/three/three.module.min.js";
import { BONES, riderPose, TEAM_BIKE } from "./rider_pose.js";

const SUIT = "#d9ded9", DARK = "#1d2326", JOINT = "#4a5355", GREEN = "#3cad49", VISOR = "#0b0f12";
const Y = new THREE.Vector3(0, 1, 0);
const v3 = (a) => new THREE.Vector3(...a);

export class Rider {
  constructor(bike = TEAM_BIKE) {
    this.bike = bike;
    this.group = new THREE.Group();
    this.mats = new Map();
    this.parts = {};
    this.parts.pelvis = this.blob([0.125, 0.12, 0.165], SUIT);
    this.parts.belly = this.blob([0.115, 0.17, 0.145], DARK);
    this.parts.chest = this.torso();
    this.parts.neck = this.bone(0.12, 0.055, 0.055, DARK);
    this.parts.head = this.helmet();
    for (const side of ["left", "right"]) {
      const s = side === "left" ? 1 : -1;
      this.parts[side] = {
        thigh: this.bone(BONES.thigh, 0.088, 0.06, SUIT, GREEN), shin: this.bone(BONES.shin, 0.06, 0.045, SUIT),
        boot: this.bone(0.19, 0.047, 0.036, DARK), cuff: this.bone(0.17, 0.054, 0.058, DARK),
        upperArm: this.bone(BONES.upperArm, 0.06, 0.047, SUIT, GREEN), foreArm: this.bone(BONES.foreArm, 0.047, 0.036, SUIT),
        shoulder: this.blob([0.072, 0.072, 0.072], JOINT), elbow: this.blob([0.05, 0.05, 0.05], JOINT),
        knee: this.blob([0.064, 0.064, 0.064], JOINT), slider: this.blob([0.045, 0.055, 0.022], GREEN), hand: this.blob([0.05, 0.042, 0.055], DARK), s,
      };
    }
    this.group.traverse((o) => { if (o.isMesh) o.castShadow = true; });
    this.pose({});
  }

  mat(color, roughness = 0.62) {
    const key = color + roughness;
    if (!this.mats.has(key)) this.mats.set(key, new THREE.MeshStandardMaterial({ color, roughness, metalness: 0 }));
    return this.mats.get(key);
  }

  mesh(geometry, color, parent = this.group, roughness) {
    const m = new THREE.Mesh(geometry, this.mat(color, roughness));
    parent.add(m);
    return m;
  }

  blob(r, color) {
    const m = this.mesh(new THREE.SphereGeometry(1, 24, 16), color);
    m.scale.set(...r);
    return m;
  }

  /** Limb from the origin along +y, thicker at the start (r0), with an optional band. */
  bone(length, r0, r1, color, band) {
    const g = new THREE.Group(), points = [];
    const at = (k) => r0 + (r1 - r0) * k + 0.012 * Math.sin(Math.PI * Math.min(k * 1.5, 1));       // a little muscle
    for (let i = 0; i <= 6; i++) { const a = (i / 6) * (Math.PI / 2); points.push(new THREE.Vector2(r0 * Math.sin(a), -r0 * Math.cos(a))); }
    for (let i = 1; i < 10; i++) points.push(new THREE.Vector2(at(i / 10), (length * i) / 10));
    for (let i = 0; i <= 6; i++) { const a = (i / 6) * (Math.PI / 2); points.push(new THREE.Vector2(r1 * Math.cos(a), length + r1 * Math.sin(a))); }
    this.mesh(new THREE.LatheGeometry(points, 20), color, g);
    if (band) this.mesh(new THREE.CylinderGeometry(at(0.5) + 0.004, at(0.38) + 0.004, length * 0.12, 20, 1, true).translate(0, length * 0.44, 0), band, g);
    this.group.add(g);
    return g;
  }

  /** Chest: y along the spine, z to the left, x to the back. */
  torso() {
    const g = new THREE.Group();
    this.mesh(new THREE.SphereGeometry(1, 28, 20).scale(0.125, 0.2, 0.185).translate(0, -0.11, 0), SUIT, g);
    this.mesh(new THREE.SphereGeometry(1, 20, 14).scale(0.075, 0.13, 0.085).translate(0.075, -0.02, 0), GREEN, g);        // speed hump
    this.group.add(g);
    return g;
  }

  /** Helmet: looks to -x. */
  helmet() {
    const g = new THREE.Group();
    this.mesh(new THREE.SphereGeometry(1, 32, 24).scale(0.142, 0.135, 0.12), SUIT, g, 0.35);
    this.mesh(new THREE.SphereGeometry(1, 24, 16).scale(0.092, 0.06, 0.088).translate(-0.066, -0.075, 0), SUIT, g, 0.35);       // chin
    // visor: a piece of a slightly bigger sphere at the front
    this.mesh(new THREE.SphereGeometry(1, 28, 12, -1.15, 2.3, 1.18, 0.62).scale(0.147, 0.14, 0.125), VISOR, g, 0.15);
    this.mesh(new THREE.SphereGeometry(1, 12, 24, Math.PI / 2 - 0.16, 0.32, 0, 1.15).rotateY(Math.PI / 2).scale(0.146, 0.139, 0.124), GREEN, g, 0.35);
    this.mesh(new THREE.SphereGeometry(1, 16, 12).scale(0.07, 0.03, 0.05).translate(0.105, 0.045, 0), GREEN, g, 0.35);       // spoiler
    this.group.add(g);
    return g;
  }

  between(part, a, b) {
    part.position.copy(v3(a));
    part.quaternion.setFromUnitVectors(Y, v3(b).sub(v3(a)).normalize());
  }

  pose(s) {
    const p = riderPose({ hang: s.rider_hang ?? 0, tuck: s.rider_tuck ?? 0 }, this.bike), P = this.parts;
    const up = v3(p.spine), left = v3(p.across), back = new THREE.Vector3().crossVectors(up, left).normalize();
    left.crossVectors(back, up).normalize();
    const turn = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(back, up, left));
    for (const part of [P.pelvis, P.belly, P.chest]) part.quaternion.copy(turn);
    P.pelvis.position.copy(v3(p.pelvis));
    P.belly.position.copy(v3(p.pelvis)).lerp(v3(p.chest), 0.42);
    P.chest.position.copy(v3(p.chest));
    this.between(P.neck, p.chest, p.head);
    P.head.position.copy(v3(p.head));
    P.head.rotation.set((p.look.roll * -Math.PI) / 180, (p.look.yaw * -Math.PI) / 180, 0.06, "YXZ");
    for (const side of ["left", "right"]) {
      const j = p.sides[side], d = P[side];
      this.between(d.thigh, j.hip, j.knee);
      this.between(d.shin, j.knee, j.ankle);
      this.between(d.cuff, v3(j.ankle).lerp(v3(j.knee), 0.42).toArray(), j.ankle);
      this.between(d.boot, j.ankle, j.toe);
      this.between(d.upperArm, j.shoulder, j.elbow);
      this.between(d.foreArm, j.elbow, j.hand);
      for (const k of ["shoulder", "elbow", "knee", "hand"]) d[k].position.copy(v3(j[k]));
      d.slider.position.set(j.knee[0] - 0.01, j.knee[1], j.knee[2] + d.s * 0.052);
    }
  }
}
