// The dummy rider of the animation: suit and helmet of vendor/rider/rider.glb
// (made by scripts/build_rider.py) moved by the bones of rider_pose.js.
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

  async load() {
    const { scene } = await new GLTFLoader().loadAsync(URL_GLB);
    scene.traverse((o) => {
      if (!o.isMesh) return;
      o.castShadow = true;
      o.frustumCulled = false;                 // its box is the one of the rest posture
      o.material.vertexColors = true;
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
      bone.position.set(...f.p);
      bone.quaternion.setFromRotationMatrix(m.makeBasis(v[0].set(...f.x), v[1].set(...f.y), v[2].set(...f.z)));
    }
  }
}
