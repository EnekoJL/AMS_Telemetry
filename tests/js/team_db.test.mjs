// Host check of the team database strip (frontend/js/team_db.js); run by tests/test_frontend_js.py.
import assert from "node:assert/strict";
import { onlyHere, teamStatus } from "../../frontend/js/team_db.js";

const shared = { connected: true, reachable: true, author: "Eneko", db_id: "d1", pending: 0 };
const sessions = [{ id: "a", shared: "d1" }, { id: "b" }, { id: "c", shared: "other" }, { id: "d", sim_data: true }];
assert.deepEqual(onlyHere({ sessions, shared }).map((s) => s.id), ["b", "c"]);
assert.deepEqual(onlyHere({ sessions, shared: { connected: false } }), []);

assert.equal(teamStatus({ remote: [], shared: { connected: false } })[0], "off");
assert.deepEqual(teamStatus({ remote: [], shared }), ["ok", "Conectada como Eneko"]);
assert.deepEqual(teamStatus({ remote: [{}, {}], shared: { ...shared, pending: 1 } }),
  ["ok", "Conectada como Eneko · 2 en Drive sin descargar · 1 cambio sin enviar"]);
assert.equal(teamStatus({ remote: [], shared: { ...shared, reachable: false, pending: 2 } })[0], "warn");
console.log("ok");
