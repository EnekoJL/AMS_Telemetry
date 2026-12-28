// The dummy rider of the animation: suit and helmet of vendor/rider/rider.glb
// (made by scripts/build_rider.py), or the painted one of the team, moved by the bones of rider_pose.js.
import * as THREE from "../vendor/three/three.module.min.js";
import { GLTFLoader } from "../vendor/three/GLTFLoader.js";
import { boneFrames, riderPose, TEAM_BIKE, upOf } from "./rider_pose.js";

const URL_GLB = new URL("../vendor/rider/rider.glb", import.meta.url).href;
const v = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()], m = new THREE.Matrix4();

export class Rider {
  constructor() {
    this.bike = TEAM_BIKE;
    this.group = new THREE.Group();
    this.bones = null;
  }

  /** renderer: to make the soft reflections of the suit and the helmet.
   *  own: address of the team's rider; the plain one when there is none.
   *  paint: one material for all of it (the ghost) instead of its own. */
  async load(renderer, own = null, paint = null) {
    const loader = new GLTFLoader();
    const answer = own && await fetch(own).catch(() => null);
    const scene = (answer && answer.status === 200
      ? await answer.arrayBuffer().then((data) => loader.parseAsync(data, "")).catch(() => loader.loadAsync(URL_GLB))
      : await loader.loadAsync(URL_GLB)).scene;
    const reflections = paint ? null : studio(renderer);
    scene.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = !paint;
      o.frustumCulled = false;                 // its box is the one of the rest posture
      if (paint) { o.material.map?.dispose(); o.material.dispose(); o.material = paint; return; }
      o.material.vertexColors = true;
      if (o.material.map) o.material.map.anisotropy = renderer.capabilities.getMaxAnisotropy();
      o.material.envMap = reflections;
      o.material.envMapIntensity = 0.55;
    });
    this.bones = Object.fromEntries(Object.keys(boneFrames(riderPose({}))).map((n) => [n, scene.getObjectByName(n)]));
    this.group.add(scene);
  }

  /** s: sample of the ride. groundAt(point of the bike) = height of the asphalt or kerb
   *  there over the plane of the tyres, metres. */
  pose(s, groundAt = () => 0) {
    if (!this.bones) return;
    const lean = s.lean_deg ?? 0, move = { hang: s.rider_hang ?? 0, tuck: s.rider_tuck ?? 0, lean }, up = upOf(lean);
    // The ground is read where the joint is and, as that moves it, again where it ends.
    const ground = { left: { knee: 0, elbow: 0 }, right: { knee: 0, elbow: 0 } };
    let p = riderPose(move, this.bike);
    for (let pass = 0; pass < 2; pass++) {
      for (const side of ["left", "right"]) for (const joint of ["knee", "elbow"]) {
        const at = p.sides[side][joint];
        if (at[1] * up[1] + at[2] * up[2] < 0.3) ground[side][joint] = Math.max(pass && ground[side][joint], ...[-0.08, 0, 0.08].map((d) => groundAt([at[0] + d, at[1], at[2]])));
      }
      p = riderPose({ ...move, ground }, this.bike);
    }
    const frames = boneFrames(p, this.bike, up);
    for (const [name, f] of Object.entries(frames)) {
      const bone = this.bones[name];
      if (!bone) continue;                     // a rider file made before this bone
      bone.position.set(...f.p);
      bone.quaternion.setFromRotationMatrix(m.makeBasis(v[0].set(...f.x), v[1].set(...f.y), v[2].set(...f.z)));
    }
  }
}

/** Something to reflect: a dim room with a bright ceiling and two light panels. */
function studio(renderer) {
  const room = new THREE.Scene(), box = new THREE.BoxGeometry(1, 1, 1);
  const wall = (color, power, size, at, side = THREE.FrontSide) => {
    const o = new THREE.Mesh(box, new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(power), side }));
    o.scale.set(...size);
    o.position.set(...at);
    room.add(o);
  };
  wall("#5b6468", 0.5, [20, 12, 20], [0, 4, 0], THREE.BackSide);
  wall("#2a2e30", 0.4, [20, 0.2, 20], [0, -1.8, 0]);
  wall("#ffffff", 5, [9, 0.2, 5], [0, 9.6, 0]);
  wall("#ffffff", 3, [0.2, 3, 8], [-9.6, 4, 2]);
  wall("#ffffff", 2.5, [8, 3, 0.2], [2, 4, 9.6]);
  const maker = new THREE.PMREMGenerator(renderer), map = maker.fromScene(room, 0.03).texture;
  maker.dispose();
  room.traverse((o) => o.material?.dispose());
  box.dispose();
  return map;
}
