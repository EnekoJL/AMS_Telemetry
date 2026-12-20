// Host check of the session labels (frontend/js/setup.js); run by tests/test_frontend_js.py.
import assert from "node:assert/strict";
import { dateLabel, sessionLabel, setupSummary } from "../../frontend/js/setup.js";

const setup = { crown: 72, dcf: "fk1_100_40_-250", ls_uH: 40, sat_pct: 100, im_min_A: -250, mod_max_pct: 95 };
assert.equal(setupSummary(setup), "72 · 100_40_-250 · L40 Sat100 · Im-250 · Mod95");
assert.equal(setupSummary({ ls_uH: 62.5 }), "L62.5");
assert.equal(setupSummary({ sat_pct: 40 }), "Sat40");
assert.equal(setupSummary({ ...setup, torque_cmd_Nm: 120 }), "72 · 100_40_-250 · L40 Sat100 · Im-250 · Mod95 · Par120");
assert.equal(setupSummary(null), "");
assert.equal(setupSummary({ name: "only a name" }), "");

assert.equal(dateLabel("2026-12-12_12-31-05"), "12-12 12:31:05");
assert.equal(dateLabel("2026-12-12_12-31-05_2"), "12-12 12:31:05");

const id = "2026-12-12_12-31-05";
assert.equal(sessionLabel({ id, setup: { ...setup, name: "T3" } }), "T3");
assert.equal(sessionLabel({ id, setup }), "72 · 100_40_-250 · L40 Sat100 · Im-250 · Mod95");
assert.equal(sessionLabel({ id, setup: null }), "12-12 12:31:05");
console.log("ok");
