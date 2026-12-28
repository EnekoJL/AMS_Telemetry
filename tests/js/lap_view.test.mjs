// "Comparar vueltas": answers that arrive late, and the finish line moved (frontend/js/lap_view.js).
import assert from "node:assert/strict";
import { element, pending, settle } from "./lib/page.mjs";
const { api } = await import("../../frontend/js/api.js");
localStorage.setItem("ams.lap.layout", JSON.stringify({ order: 5, collapsed: "x" }));      // broken: the default one
const { LapView } = await import("../../frontend/js/lap_view.js");
const { state } = await import("../../frontend/js/state.js");

const answer = (tag) => ({ tag, ref_n: 1, length_m: 1000, laps: [1, 2, 3, 4].map((n) => ({ n, time_s: 60 + n, length_m: 1000 })) });
const errors = [];
const view = new LapView(element(), { toast: (m) => errors.push(m) });
let drawn = [];
view.render = () => drawn.push(view.res?.tag);
state.laps = { laps: [1, 2, 3, 4].map((n) => ({ kind: "lap", n, cut: n === 2 })) };

// A is slow, B is opened meanwhile
const slow = pending();
api.lapCompare = (id) => (id === "A" ? slow.promise : Promise.resolve(answer(id)));
state.sessionId = "A";
view.show();
state.sessionId = "B";
view.reset();
await settle();
slow.resolve(answer("A"));
await settle();
assert.deepEqual([view.sid, view.res.tag, drawn], ["B", "B", ["B"]]);
assert.deepEqual([...view.selected.keys()], [1, 3, 4]);          // the reference and the fastest whole ones

// a late error says nothing either
const failing = pending();
api.lapCompare = (id) => (id === "C" ? failing.promise : Promise.resolve(answer(id)));
state.sessionId = "C";
view.reset();
state.sessionId = "B";
view.reset();
await settle();
failing.reject(new Error("late"));
await settle();
assert.deepEqual([errors, view.res.tag], [[], "B"]);

// closed and opened again: nothing is asked; after moving the finish line, it is
let asked = 0;
api.lapCompare = async (id) => { asked++; return answer(id); };
view.hide();
await view.show();
assert.equal(asked, 0);
view.hide();
view.reset();
await view.show();
assert.equal(asked, 1);

// two references one after the other: the last one stays
const one = pending(), two = pending();
api.lapCompare = (_id, ref) => (ref === 2 ? one : two).promise;
view.load(2);
view.load(3);
two.resolve({ ...answer("ref3"), ref_n: 3 });
await settle();
one.resolve({ ...answer("ref2"), ref_n: 2 });
await settle();
assert.equal(view.res.tag, "ref3");

// a current error is shown
api.lapCompare = async () => { throw new Error("sin vueltas"); };
await view.load(null);
assert.deepEqual([errors, view.res], [["sin vueltas"], null]);
console.log("ok");
