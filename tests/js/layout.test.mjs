// Saved layout with parts that are not what they should be (frontend/js/layout.js).
import assert from "node:assert/strict";
import "./lib/page.mjs";

localStorage.setItem("amsviewer.layout.v1", JSON.stringify({
  order: ["torque", "gone", "custom-2", "speed"], hidden: null, collapsed: 3, channels: { torque: "x", rpm: ["inverter.rpm"] }, extra: null,
  custom: [{ id: "custom-2", title: "Mía" }, null, { title: "sin id" }], mapRotation: 90 }));
const { addCustomChart, enabledChannels, extraChannels, layout, panelDef } = await import("../../frontend/js/layout.js");
const { PANELS } = await import("../../frontend/js/panels.js");

assert.deepEqual([layout.hidden, layout.collapsed, layout.extra, layout.seen], [{}, {}, {}, {}]);
assert.deepEqual(layout.channels, { rpm: ["inverter.rpm"] });
assert.equal(layout.mapRotation, 90);
assert.deepEqual(layout.custom, [{ id: "custom-2", title: "Mía" }]);
assert.ok(!layout.order.includes("gone"));
for (const p of PANELS) assert.equal(layout.order.filter((id) => id === p.id).length, 1, p.id);
assert.equal(layout.order[layout.order.indexOf("speed") + 1], "lean");       // a panel added later goes after its neighbour
assert.ok(enabledChannels(PANELS.find((p) => p.id === "torque")).length > 0);
assert.deepEqual(extraChannels("torque"), []);
assert.equal(addCustomChart(), "custom-3");
assert.equal(panelDef("custom-2").title, "Mía");
assert.equal(panelDef("gone"), null);
console.log("ok");
