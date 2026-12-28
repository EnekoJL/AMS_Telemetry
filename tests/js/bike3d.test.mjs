// Parts of the scene that need no picture (frontend/js/bike3d.js).
import assert from "node:assert/strict";
import "./lib/page.mjs";
import * as THREE from "../../frontend/vendor/three/three.module.min.js";
const { BikeScene } = await import("../../frontend/js/bike3d.js");

const bare = () => Object.assign(Object.create(BikeScene.prototype), { renderer: { capabilities: { getMaxAnisotropy: () => 1 } }, scene: new THREE.Scene() });
const bike = () => { const g = new THREE.Group(); g.add(new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshLambertMaterial())); return g; };

{ // the rider of the ghost did not load: said, and tried again the next time
  const s = bare();
  let tries = 0;
  s.buildGhost = () => { s.ghost = { rider: { load: async () => { if (++tries === 1) throw new Error("net"); } } }; };
  await assert.rejects(s.addGhost(), /net/);
  await s.addGhost();
  await s.addGhost();
  assert.equal(tries, 2);
}
{ // another model takes the place of the first: that one is freed, after the ghost let go of it
  const s = bare(), first = bike(), freed = [];
  s.bike = { setModel() {} };
  s.setBike(first);
  s.ghost = {};
  s.dressGhost = () => freed.push("ghost dressed");
  first.children[0].geometry.addEventListener("dispose", () => freed.push("shape"));
  first.children[0].material.addEventListener("dispose", () => freed.push("paint"));
  const team = bike();
  team.children[0].geometry.addEventListener("dispose", () => freed.push("WRONG"));
  s.setBike(team);
  assert.deepEqual(freed, ["ghost dressed", "shape", "paint"]);
}
console.log("ok");
